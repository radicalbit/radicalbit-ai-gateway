"""JSON-RPC proxy to a route's A2A agents: hop limit, task ownership, task
state, SSE relay, and the A2A_INVOCATION event of every call.

The upstream response is relayed as-is, except ListTasks results, which are
filtered to the caller's tasks. SSE is relayed chunk by chunk as it arrives; a
side parser reads the ``data:`` payloads only to record task state.
"""

from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from dataclasses import dataclass
import json
import logging
from typing import Any
from uuid import UUID

from fastapi import Response
from fastapi.responses import JSONResponse
import httpx

from radicalbit_ai_gateway.a2a_proxy import jsonrpc
from radicalbit_ai_gateway.a2a_proxy.headers import (
    HOPS_HEADER,
    build_upstream_headers,
    response_headers,
)
from radicalbit_ai_gateway.a2a_proxy.jsonrpc import RequestId
from radicalbit_ai_gateway.a2a_proxy.sse import SseDataParser
from radicalbit_ai_gateway.db.dao.a2a_task_dao import A2aTaskDAO
from radicalbit_ai_gateway.endpoints.common.streaming_response import (
    StreamingResponseWithStatusCode,
)
from radicalbit_ai_gateway.events.events_processor import emit_event
from radicalbit_ai_gateway.middleware.request_event_context import RequestEventContext
from radicalbit_ai_gateway.models.a2a_agent import A2aAgent
from radicalbit_ai_gateway.models.a2a_task import A2aTaskOwner
from radicalbit_ai_gateway.models.event_payload import A2aInvocationEventPayload
from radicalbit_ai_gateway.models.event_type import EventType
from radicalbit_ai_gateway.models.request_identity import RequestIdentity
from radicalbit_ai_gateway.telemetry.tracing import record_error, task
from radicalbit_ai_gateway.utils.app_config import get_app_config
from radicalbit_ai_gateway.utils.trace_attributes import set_a2a_attributes

logger = logging.getLogger(get_app_config().log_config.logger_name)

UPSTREAM_CONNECT_TIMEOUT = 5.0

OnEvent = Callable[[str], Awaitable[None]]


def _is_sse(response: httpx.Response) -> bool:
    content_type = str(response.headers.get('content-type', ''))
    return content_type.startswith('text/event-stream')


def _sse_error_frame(request_id: RequestId, message: str) -> bytes:
    body = jsonrpc.error_response(request_id, jsonrpc.INTERNAL_ERROR, message)
    return f'event: error\ndata: {json.dumps(body)}\n\n'.encode()


@dataclass
class A2aCall:
    """One JSON-RPC call to an agent, as the gateway learns about it: what
    its A2A_INVOCATION event records, and the REQUEST event it reports a
    JSON-RPC error to.

    ``identity`` is None when the caller's key or the route is unknown: the
    event is then not emitted, as it would credit no key, or a route the
    caller made up. The REQUEST event still records the refusal.

    ``task_id`` is the task the call named, refused or not, else the one the
    agent answered with: a task's history shows who was refused on it.
    """

    identity: RequestIdentity | None
    request_ctx: RequestEventContext | None
    agent: str = ''
    method: str = ''
    task_id: str = ''
    context_id: str = ''
    state: str = ''
    hops: int = 0
    denied: str = ''

    def streamed(self) -> None:
        if self.request_ctx is not None:
            self.request_ctx.is_streaming = True

    def failed(self, code: object) -> None:
        """Report a JSON-RPC error answered over HTTP 200: the REQUEST event
        reads it back to record the call as an error, as MCP's are.
        """
        if self.request_ctx is not None:
            self.request_ctx.error_type = 'a2a_jsonrpc_error'
            self.request_ctx.error_code = None if code is None else str(code)

    def emit(self) -> None:
        """Report the call to the events pipeline, once it is answered.

        Never raises: recording usage must not be able to fail an A2A call.
        """
        if self.identity is None:
            return
        try:
            emit_event(
                A2aInvocationEventPayload(
                    **self.identity.event_fields(),
                    event_type=EventType.A2A_INVOCATION,
                    value=1.0,
                    a2a_method=self.method,
                    a2a_agent=self.agent,
                    a2a_task_id=self.task_id,
                    a2a_context_id=self.context_id,
                    a2a_state=self.state,
                    a2a_hops=self.hops,
                    a2a_denied=self.denied,
                )
            )
        except Exception:
            logger.exception('Failed to record A2A %s invocation', self.method)


@dataclass(frozen=True)
class _Upstream:
    """An agent's response, its body unread, and the client it came through."""

    client: httpx.AsyncClient
    response: httpx.Response

    async def close(self) -> None:
        await self.response.aclose()
        await self.client.aclose()


class A2aService:
    """Proxies JSON-RPC requests to A2A agents and records who owns which task."""

    def __init__(
        self,
        task_dao: A2aTaskDAO,
        http_client_factory: Callable[[], httpx.AsyncClient] | None = None,
    ) -> None:
        self._task_dao = task_dao
        self._http_client_factory = http_client_factory or httpx.AsyncClient

    def reject(
        self,
        request_id: RequestId,
        code: int,
        message: str,
        call: A2aCall,
        denied: str,
    ) -> JSONResponse:
        """Refuse a request gateway-side: a JSON-RPC error over HTTP 200.
        ``denied`` names the check that refused it.
        """
        set_a2a_attributes(denied=denied)
        record_error(message)
        call.denied = denied
        call.failed(code)
        call.emit()
        return JSONResponse(jsonrpc.error_response(request_id, code, message))

    def refuse(
        self, raw_body: bytes, message: str, call: A2aCall, denied: str
    ) -> JSONResponse:
        """Refuse a request admission turned away, recording what it asked."""
        try:
            body = json.loads(raw_body)
        except ValueError:
            body = None
        method = body.get('method') if isinstance(body, dict) else None
        if isinstance(body, dict) and isinstance(method, str):
            params = body.get('params')
            call.method = method
            call.task_id = (
                jsonrpc.referenced_task_id(
                    method, params if isinstance(params, dict) else {}
                )
                or ''
            )
        request_id = jsonrpc.request_id_of(body)
        return self.reject(request_id, jsonrpc.INVALID_REQUEST, message, call, denied)

    async def handle(
        self,
        *,
        project_uuid: UUID,
        route_name: str,
        agent: A2aAgent,
        owner: A2aTaskOwner,
        max_hops: int,
        raw_body: bytes,
        headers: Mapping[str, str],
        call: A2aCall,
    ) -> Response:
        """Proxy one JSON-RPC request from ``owner`` to ``agent``; record it
        in ``call``, emitted once the call is answered.
        """
        call.agent = agent.alias
        try:
            body = json.loads(raw_body)
        except ValueError:
            return self.reject(
                None, jsonrpc.PARSE_ERROR, 'Parse error', call, 'invalid'
            )
        request_id = jsonrpc.request_id_of(body)
        method = body.get('method') if isinstance(body, dict) else None
        if not isinstance(method, str):
            message = 'Invalid Request'
            return self.reject(
                request_id, jsonrpc.INVALID_REQUEST, message, call, 'invalid'
            )
        call.method = method
        params = body.get('params')
        if not isinstance(params, dict):
            params = {}
        set_a2a_attributes(method=method, agent=agent.alias)

        # Hop counting is cooperative: it only works if agents propagate the
        # header on their own calls through the gateway.
        try:
            received = int(headers.get(HOPS_HEADER) or 0)
        except ValueError:
            received = -1
        if received < 0:
            message = 'Invalid X-RB-A2A-Hops header'
            return self.reject(
                request_id, jsonrpc.INVALID_REQUEST, message, call, 'invalid'
            )
        hops = received + 1
        call.hops = hops
        set_a2a_attributes(hops=hops)
        if hops > max_hops:
            message = f'A2A hop limit exceeded (max_hops={max_hops})'
            return self.reject(
                request_id, jsonrpc.HOP_LIMIT_EXCEEDED, message, call, 'hop_limit'
            )

        # Ownership, before anything reaches the agent. Unknown and foreign
        # tasks answer the same, so a caller cannot probe other callers' ids.
        task_id = jsonrpc.referenced_task_id(method, params)
        if task_id is not None:
            call.task_id = task_id
            if not await self._owns(
                project_uuid, route_name, agent.alias, task_id, owner
            ):
                return self.reject(
                    request_id,
                    jsonrpc.TASK_NOT_FOUND,
                    'Task not found',
                    call,
                    'not_owned',
                )
            set_a2a_attributes(task_id=task_id)

        unreachable = f"Upstream agent '{agent.alias}' unreachable"
        upstream = await self._send(
            agent, raw_body, build_upstream_headers(agent, headers, hops)
        )
        if upstream is None:
            return self.reject(
                request_id,
                jsonrpc.INTERNAL_ERROR,
                unreachable,
                call,
                'upstream_unreachable',
            )

        async def record(payload: Any) -> None:
            if not isinstance(payload, dict):
                return
            error = payload.get('error')
            if isinstance(error, dict):
                call.failed(error.get('code'))
            if method not in jsonrpc.TASK_RESULT_METHODS:
                return
            for update in jsonrpc.task_updates(payload.get('result')):
                set_a2a_attributes(
                    task_id=update.task_id,
                    context_id=update.context_id,
                    state=update.state,
                )
                call.task_id = call.task_id or update.task_id
                call.context_id = update.context_id or call.context_id
                call.state = update.state or call.state
                await self._task_dao.upsert(
                    project_uuid, route_name, agent.alias, update, owner, hops
                )

        if _is_sse(upstream.response):

            async def on_event(data: str) -> None:
                try:
                    await record(json.loads(data))
                except Exception:
                    # A bad event or a store failure must not cut the stream.
                    logger.exception(
                        'Failed to record an SSE event from %s', agent.alias
                    )

            call.streamed()
            return self._relay(upstream, request_id, call, on_event)

        try:
            raw = await upstream.response.aread()
        except httpx.HTTPError as exc:
            logger.warning('A2A agent %s response broke: %r', agent.alias, exc)
            return self.reject(
                request_id,
                jsonrpc.INTERNAL_ERROR,
                unreachable,
                call,
                'upstream_unreachable',
            )
        finally:
            await upstream.close()
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None  # not JSON-RPC: relayed untouched
        await record(payload)
        if isinstance(payload, dict) and method == 'ListTasks':
            if await self._filter_list_tasks(
                payload, project_uuid, route_name, agent.alias, owner
            ):
                raw = json.dumps(payload).encode()
        call.emit()
        return Response(
            content=raw,
            status_code=upstream.response.status_code,
            media_type=upstream.response.headers.get(
                'content-type', 'application/json'
            ),
            headers=response_headers(upstream.response.headers),
        )

    async def tasks(
        self, project_uuid: UUID, route_name: str, owner_key_uuid: UUID
    ) -> list[dict[str, Any]]:
        """Return the tasks a key owns on a route."""
        rows = await self._task_dao.list_by_owner(
            project_uuid, route_name, owner_key_uuid
        )
        return [
            {
                'id': row.task_id,
                'agent': row.agent_alias,
                'context_id': row.context_id,
                'state': row.state,
                'hops': row.hops,
                'created_at': row.created_at.isoformat(),
                'updated_at': row.updated_at.isoformat(),
            }
            for row in rows
        ]

    @task(name='a2a_task_ownership')
    async def _owns(
        self,
        project_uuid: UUID,
        route_name: str,
        agent_alias: str,
        task_id: str,
        owner: A2aTaskOwner,
    ) -> bool:
        record = await self._task_dao.get(
            project_uuid, route_name, agent_alias, task_id
        )
        return record is not None and record.owner_key_uuid == owner.key_uuid

    async def _send(
        self, agent: A2aAgent, raw_body: bytes, headers: dict[str, str]
    ) -> _Upstream | None:
        """Send the request; return the response with its body still unread,
        None if the agent cannot be reached.
        """
        client = self._http_client_factory()
        request = client.build_request(
            'POST',
            agent.url,
            content=raw_body,
            headers=headers,
            timeout=httpx.Timeout(agent.timeout, connect=UPSTREAM_CONNECT_TIMEOUT),
        )
        try:
            return _Upstream(client, await client.send(request, stream=True))
        except httpx.HTTPError as exc:
            await client.aclose()
            # The alias only: the agent's url can carry credentials.
            logger.warning('A2A agent %s unreachable: %r', agent.alias, exc)
            return None

    async def _filter_list_tasks(
        self,
        payload: dict[str, Any],
        project_uuid: UUID,
        route_name: str,
        agent_alias: str,
        owner: A2aTaskOwner,
    ) -> bool:
        """Keep only the caller's tasks. Never records them: the agent lists
        other callers' tasks too.
        """
        result = payload.get('result')
        if not isinstance(result, dict) or not isinstance(result.get('tasks'), list):
            return False
        rows = await self._task_dao.list_by_owner(
            project_uuid, route_name, owner.key_uuid, agent_alias
        )
        owned = {row.task_id for row in rows}
        result['tasks'] = [
            t for t in result['tasks'] if isinstance(t, dict) and t.get('id') in owned
        ]
        if 'totalSize' in result:  # the upstream count would leak other callers' volume
            result['totalSize'] = len(result['tasks'])
        return True

    @staticmethod
    def _relay(
        upstream: _Upstream,
        request_id: RequestId,
        call: A2aCall,
        on_event: OnEvent,
    ) -> StreamingResponseWithStatusCode:
        """Relay an upstream SSE response chunk by chunk, as it arrives; emit
        ``call`` once the stream is over, however it ends.
        """
        agent_alias = call.agent

        async def chunks() -> AsyncGenerator[bytes]:
            parser = SseDataParser()
            try:
                async for chunk in upstream.response.aiter_bytes():
                    yield chunk  # relayed first: observing must not add latency
                    for data in parser.feed(chunk):
                        await on_event(data)
            except httpx.HTTPError as exc:
                logger.warning('A2A agent %s stream broke: %r', agent_alias, exc)
                record_error(exc)
                call.failed(jsonrpc.INTERNAL_ERROR)
                message = f"Upstream agent '{agent_alias}' stream interrupted"
                yield _sse_error_frame(request_id, message)
            finally:
                await upstream.close()

        body = chunks()
        response = StreamingResponseWithStatusCode(
            body,
            status_code=upstream.response.status_code,
            media_type='text/event-stream',
            headers={
                **response_headers(upstream.response.headers),
                'Cache-Control': 'no-cache',
                'X-Accel-Buffering': 'no',
            },
        )
        # A client that leaves mid-stream leaves the body suspended: closing
        # it closes the upstream.
        response.when_sent(body.aclose)

        async def emit() -> None:
            call.emit()

        response.when_sent(emit)
        return response
