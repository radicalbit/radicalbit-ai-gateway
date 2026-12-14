"""JSON-RPC proxy to a route's A2A agents: hop limit, task state, SSE relay,
the A2A_INVOCATION event of every call and the A2A_TASK_STATUS event of every
task state change it observes.

There is no task ownership check: any key admitted on the route reaches any
task of the route's agents. The key that created a task is recorded only.

The upstream response is relayed as-is. SSE is relayed chunk by chunk as it
arrives; a side parser reads the ``data:`` payloads only to record task state.

The call to the agent is a span of its own, ``a2a_upstream_request``: it ends
with the answer, or with the stream it relays. What the agent answered (task,
state, JSON-RPC error) is recorded on it as it comes, then on the request's
span once the call is over.
"""

from collections.abc import AsyncGenerator, AsyncIterable, Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import logging
from typing import Any
from uuid import UUID

from fastapi import Response
from fastapi.responses import JSONResponse
import httpx
from starlette.responses import Content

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
from radicalbit_ai_gateway.models.a2a_task import (
    INPUT_WAIT_STATES,
    WORKING_STATE,
    A2aTaskOwner,
    A2aTaskUpdate,
)
from radicalbit_ai_gateway.models.event_payload import (
    A2aInvocationEventPayload,
    A2aTaskStatusEventPayload,
)
from radicalbit_ai_gateway.models.event_type import EventType
from radicalbit_ai_gateway.models.request_identity import RequestIdentity
from radicalbit_ai_gateway.telemetry.tracing import record_error, task
from radicalbit_ai_gateway.utils.app_config import get_app_config
from radicalbit_ai_gateway.utils.trace_attributes import (
    OperationCategory,
    set_a2a_attributes,
    set_operation_category,
)

logger = logging.getLogger(get_app_config().log_config.logger_name)

UPSTREAM_CONNECT_TIMEOUT = 5.0

OnEvent = Callable[[str], Awaitable[None]]
OnPayload = Callable[[Any], Awaitable[None]]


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
    agent answered with: a task's history shows every call made on it.

    ``error`` and ``error_code`` are the JSON-RPC error the call was answered
    with, if any, for the trace.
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
    error: str = ''
    error_code: str = ''

    def streamed(self) -> None:
        if self.request_ctx is not None:
            self.request_ctx.is_streaming = True

    def failed(self, code: object, message: str) -> None:
        """Report a JSON-RPC error answered over HTTP 200: the REQUEST event
        reads it back to record the call as an error, as MCP's are.
        """
        self.error = message
        self.error_code = '' if code is None else str(code)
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

    def emit_status(
        self, update: A2aTaskUpdate, state: str, observed_at: datetime
    ) -> None:
        """Report that the task of ``update`` entered ``state`` during the
        call, at ``observed_at``.

        Never raises, as ``emit``.
        """
        if self.identity is None:
            return
        try:
            emit_event(
                A2aTaskStatusEventPayload(
                    **self.identity.event_fields(),
                    event_type=EventType.A2A_TASK_STATUS,
                    value=1.0,
                    a2a_method=self.method,
                    a2a_agent=self.agent,
                    a2a_task_id=update.task_id,
                    a2a_context_id=update.context_id or '',
                    a2a_state=state,
                    a2a_hops=self.hops,
                    observed_at=observed_at,
                )
            )
        except Exception:
            logger.exception('Failed to record A2A task %s status', update.task_id)


class _TaskStatuses:
    """The task states one call observes: an A2A_TASK_STATUS event for each
    state change, a task's journey.

    A task's previous state is the one stored for it (``a2a_task``) when the
    call first sees the task, then the last one the call saw: a stream that
    repeats a state records it once. A task seen for the first time records
    its first state.

    The caller's answer ends a wait. When a SendMessage or
    SendStreamingMessage names a task last seen INPUT_REQUIRED or
    AUTH_REQUIRED, and the agent then reports another state, the task is
    recorded WORKING from the moment the request reached the gateway, then in
    the state the agent reported, if not WORKING, when observed. An answer
    the agent asks again for (the same state, or an echo of the task still
    waiting) ends nothing.

    Times are the gateway's: when it observed a state, not the agent's
    status timestamp, as the agents' clocks are not trusted.

    The gateway sees only the transitions that pass through it: all those of
    a stream it relays, the current state of each GetTask (as precise as the
    caller's polling), none of those an agent pushes to a client's webhook.
    """

    def __init__(
        self,
        task_dao: A2aTaskDAO,
        project_uuid: UUID,
        route_name: str,
        call: A2aCall,
        resumed_task_id: str | None,
    ) -> None:
        self._task_dao = task_dao
        self._project_uuid = project_uuid
        self._route_name = route_name
        self._call = call
        self._resumed_task_id = resumed_task_id
        self._arrived_at = datetime.now(tz=UTC)
        self._states: dict[str, str | None] = {}

    async def observe(self, update: A2aTaskUpdate) -> None:
        """Record ``update``'s state if it changed; call it before the task
        store is updated, which it reads the previous state from.
        """
        if not update.state:
            return
        if update.task_id not in self._states:
            stored = await self._task_dao.get(
                self._project_uuid, self._route_name, self._call.agent, update.task_id
            )
            self._states[update.task_id] = stored.state if stored else None
        previous = self._states[update.task_id]
        if update.state == previous:
            return
        self._states[update.task_id] = update.state
        if update.task_id == self._resumed_task_id and previous in INPUT_WAIT_STATES:
            self._resumed_task_id = None
            self._call.emit_status(update, WORKING_STATE, self._arrived_at)
            if update.state == WORKING_STATE:
                return
        self._call.emit_status(update, update.state, datetime.now(tz=UTC))


@dataclass(frozen=True)
class _Upstream:
    """An agent's response, its body unread, and the client it came through."""

    client: httpx.AsyncClient
    response: httpx.Response

    async def close(self) -> None:
        await self.response.aclose()
        await self.client.aclose()


class _AgentRequest:
    """A request to an agent, ready to send, and what records its answer.

    Not a dataclass: the agent call's span records it by its class name
    only, as its input. The request carries the agent's url and static
    headers, which can hold credentials.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        request: httpx.Request,
        request_id: RequestId,
        call: A2aCall,
        record: OnPayload,
    ) -> None:
        self.client = client
        self.request = request
        self.request_id = request_id
        self.call = call
        self.record = record


class _Answer:
    """An agent's response, read whole. The agent call's span records its
    JSON-RPC payload, None if it is not JSON, as its output (``to_json``).
    """

    def __init__(self, response: httpx.Response, payload: Any) -> None:
        self.response = response
        self.payload = payload

    def to_json(self) -> object:
        return self.payload


class A2aService:
    """Proxies JSON-RPC requests to A2A agents and records which key created
    which task.
    """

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
        call.denied = denied
        call.failed(code, message)
        self._record_outcome(call)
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

        task_id = jsonrpc.referenced_task_id(method, params)
        if task_id is not None:
            call.task_id = task_id
            set_a2a_attributes(task_id=task_id)
        statuses = _TaskStatuses(
            self._task_dao,
            project_uuid,
            route_name,
            call,
            task_id if method in jsonrpc.SEND_METHODS else None,
        )

        async def record(payload: Any) -> None:
            if not isinstance(payload, dict):
                return
            error = payload.get('error')
            if isinstance(error, dict):
                message = error.get('message')
                call.failed(
                    error.get('code'),
                    message if isinstance(message, str) else 'JSON-RPC error',
                )
                set_a2a_attributes(error_code=call.error_code or None)
                record_error(call.error)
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
                await statuses.observe(update)
                await self._task_dao.upsert(
                    project_uuid, route_name, agent.alias, update, owner, hops
                )

        client = self._http_client_factory()
        request = client.build_request(
            'POST',
            agent.url,
            content=raw_body,
            headers=build_upstream_headers(agent, headers, hops),
            timeout=httpx.Timeout(agent.timeout, connect=UPSTREAM_CONNECT_TIMEOUT),
        )
        set_operation_category(OperationCategory.INVOCATION)
        try:
            answer = await self._call_agent(
                body, _AgentRequest(client, request, request_id, call, record)
            )
        except httpx.HTTPError as exc:
            # The alias only: the agent's url can carry credentials.
            logger.warning('A2A agent %s unreachable: %r', agent.alias, exc)
            return self.reject(
                request_id,
                jsonrpc.INTERNAL_ERROR,
                f"Upstream agent '{agent.alias}' unreachable",
                call,
                'upstream_unreachable',
            )
        if isinstance(answer, StreamingResponseWithStatusCode):
            answer.body_iterator = self._then_record_outcome(answer.body_iterator, call)
            return answer
        self._record_outcome(call)
        call.emit()
        response = answer.response
        return Response(
            content=response.content,
            status_code=response.status_code,
            media_type=response.headers.get('content-type', 'application/json'),
            headers=response_headers(response.headers),
        )

    async def tasks(
        self, project_uuid: UUID, route_name: str, owner_key_uuid: UUID
    ) -> list[dict[str, Any]]:
        """Return the tasks a key created on a route."""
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

    @task(name='a2a_upstream_request')
    async def _call_agent(
        self, message: Any, agent_request: _AgentRequest
    ) -> _Answer | StreamingResponseWithStatusCode:
        """Send ``message``, the JSON-RPC request, to the agent; return its
        answer read whole, or the response relaying its stream. The span ends
        with the stream (see ``tracing``).

        Raises ``httpx.HTTPError`` if the agent cannot be reached, or its
        answer breaks before it is read.
        """
        client, call = agent_request.client, agent_request.call
        try:
            response = await client.send(agent_request.request, stream=True)
        except httpx.HTTPError:
            await client.aclose()
            raise
        upstream = _Upstream(client, response)
        set_a2a_attributes(upstream_status=response.status_code)
        if _is_sse(response):

            async def on_event(data: str) -> None:
                try:
                    await agent_request.record(json.loads(data))
                except Exception:
                    # A bad event or a store failure must not cut the stream.
                    logger.exception(
                        'Failed to record an SSE event from %s', call.agent
                    )

            call.streamed()
            return self._relay(upstream, agent_request.request_id, call, on_event)

        try:
            raw = await response.aread()
        finally:
            await upstream.close()
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None  # not JSON-RPC: relayed untouched
        await agent_request.record(payload)
        return _Answer(response, payload)

    @staticmethod
    def _record_outcome(call: A2aCall) -> None:
        """Record on the current span, the request's, how the call ended."""
        set_a2a_attributes(
            task_id=call.task_id or None,
            context_id=call.context_id or None,
            state=call.state or None,
            denied=call.denied or None,
            error_code=call.error_code or None,
        )
        if call.error:
            record_error(call.error)

    @classmethod
    async def _then_record_outcome(
        cls, body: AsyncIterable[Content], call: A2aCall
    ) -> AsyncGenerator[Content]:
        """Relay ``body``, then record how the call ended on the request's
        span.

        The agent call's span is the current one while its stream is read:
        it is the request's again once the stream is over.
        """
        async for chunk in body:
            yield chunk
        cls._record_outcome(call)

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
                message = f"Upstream agent '{agent_alias}' stream interrupted"
                call.failed(jsonrpc.INTERNAL_ERROR, message)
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
