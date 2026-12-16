"""JSON-RPC proxy to a route's A2A agents: hop limit, task state, the
A2A_INVOCATION event of every call and the A2A_TASK_STATUS event of every
task state change it observes.

There is no task ownership check: any key admitted on the route reaches any
task of the route's agents. The key that created a task is recorded only.

The call to the agent is the upstream client's (``A2aUpstreamClient.send``),
a span of its own: it ends with the answer, or with the stream it relays.
What the agent answered (task, state, JSON-RPC error) is recorded on it as it
comes, then on the request's span once the call is over.
"""

from collections.abc import AsyncGenerator, AsyncIterable
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import logging
from typing import Any
from uuid import UUID

from fastapi import Request

from radicalbit_ai_gateway.a2a_proxy import jsonrpc as a2a_jsonrpc
from radicalbit_ai_gateway.a2a_proxy.card import agent_rpc_url, rewrite_card
from radicalbit_ai_gateway.a2a_proxy.errors import A2aUpstreamError
from radicalbit_ai_gateway.a2a_proxy.headers import HOPS_HEADER
from radicalbit_ai_gateway.a2a_proxy.upstream_client import (
    A2aUpstreamClient,
    A2aUpstreamStream,
)
from radicalbit_ai_gateway.db.dao.a2a_task_dao import A2aTaskDAO
from radicalbit_ai_gateway.events.events_processor import emit_event
from radicalbit_ai_gateway.middleware.request_event_context import RequestEventContext
from radicalbit_ai_gateway.models.a2a_agent import DEFAULT_A2A_MAX_HOPS, A2aAgent
from radicalbit_ai_gateway.models.a2a_authorized_request import A2aAuthorizedRequest
from radicalbit_ai_gateway.models.a2a_dispatch_result import A2aDispatchResult
from radicalbit_ai_gateway.models.a2a_proxy_dto import A2aRouteTaskDTO, A2aRouteTasksDTO
from radicalbit_ai_gateway.models.a2a_task import (
    INPUT_WAIT_STATES,
    WORKING_STATE,
    A2aTaskUpdate,
)
from radicalbit_ai_gateway.models.auth_dto import KeyDetails
from radicalbit_ai_gateway.models.event_payload import (
    A2aInvocationEventPayload,
    A2aTaskStatusEventPayload,
)
from radicalbit_ai_gateway.models.event_type import EventType
from radicalbit_ai_gateway.models.project_entry import ProjectEntry
from radicalbit_ai_gateway.models.request_identity import RequestIdentity
from radicalbit_ai_gateway.telemetry.tracing import record_error
from radicalbit_ai_gateway.utils import jsonrpc
from radicalbit_ai_gateway.utils.app_config import get_app_config
from radicalbit_ai_gateway.utils.exceptions import A2aError, ApiKeyError, AppError
from radicalbit_ai_gateway.utils.request_context import get_current_request_tags
from radicalbit_ai_gateway.utils.trace_attributes import (
    OperationCategory,
    set_a2a_attributes,
    set_operation_category,
    set_trace_attributes,
)

logger = logging.getLogger(get_app_config().log_config.logger_name)

# The headers a relayed stream is answered with, besides the agent's.
SSE_HEADERS = {'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'}


def _project_entry(request: Request, project_name: str) -> ProjectEntry | None:
    entry: object = request.app.state.project_configs.get(project_name)
    return entry if isinstance(entry, ProjectEntry) else None


def _denied(error: AppError) -> str:
    """Name the admission check that refused a request, as A2A_DENIED does."""
    if isinstance(error, ApiKeyError):
        return 'unauthenticated'
    if error.code == 'a2a_key_not_bound':
        return 'not_member'
    if error.status_code == 429:
        return 'limit_exceeded'
    return 'invalid'  # unknown route or agent


@dataclass
class A2aCall:
    """One JSON-RPC call to an agent, as the gateway learns about it: what
    its A2A_INVOCATION event records, and the JSON-RPC error it was answered
    with, if any, for the trace.

    ``envelope`` is the fields every event about the call carries. It is None
    when the caller's key or the route is unknown: no event is then emitted,
    as it would credit no key, or a route the caller made up. The REQUEST
    event still records the refusal.

    ``task_id`` is the task the call named, refused or not, else the one the
    agent answered with: a task's history shows every call made on it.
    """

    envelope: dict[str, str] | None
    agent: str = ''
    method: str = ''
    task_id: str = ''
    context_id: str = ''
    state: str = ''
    hops: int = 0
    denied: str = ''
    error: str = ''
    error_code: int | None = None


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
        agent_id: str,
        resumed_task_id: str | None,
    ) -> None:
        self._task_dao = task_dao
        self._project_uuid = project_uuid
        self._route_name = route_name
        self._agent_id = agent_id
        self._resumed_task_id = resumed_task_id
        self._arrived_at = datetime.now(tz=UTC)
        self._states: dict[str, str | None] = {}

    async def observe(self, update: A2aTaskUpdate) -> list[tuple[str, datetime]]:
        """Return the states ``update`` records, each with when it began; call
        it before the task store is updated, which it reads the previous state
        from.
        """
        if not update.state:
            return []
        if update.task_id not in self._states:
            stored = await self._task_dao.get(
                self._project_uuid, self._route_name, self._agent_id, update.task_id
            )
            self._states[update.task_id] = stored.state if stored else None
        previous = self._states[update.task_id]
        if update.state == previous:
            return []
        self._states[update.task_id] = update.state
        if update.task_id == self._resumed_task_id and previous in INPUT_WAIT_STATES:
            self._resumed_task_id = None
            if update.state == WORKING_STATE:
                return [(WORKING_STATE, self._arrived_at)]
            return [
                (WORKING_STATE, self._arrived_at),
                (update.state, datetime.now(tz=UTC)),
            ]
        return [(update.state, datetime.now(tz=UTC))]


class A2aService:
    """Proxies JSON-RPC requests to a route's A2A agents and records which key
    created which task.
    """

    def __init__(self, task_dao: A2aTaskDAO, upstream_client: A2aUpstreamClient):
        self._task_dao = task_dao
        self._upstream_client = upstream_client

    def open(
        self, request: Request, project_name: str, route_name: str, request_uuid: str
    ) -> str:
        """Attribute the request before any check can refuse it; return the
        project's uuid ('' for an unknown project).

        Every outcome (a missing, invalid or unbound key, an unknown route)
        still names the route and project it targeted in both the span and
        the REQUEST event.
        """
        entry = _project_entry(request, project_name)
        project_uuid = str(entry.uuid) if entry else ''
        set_trace_attributes(
            request_uuid=request_uuid,
            project_uuid=project_uuid,
            project_name=project_name,
            route_name=route_name,
            tags=list(get_current_request_tags()),
        )
        ctx = RequestEventContext.get_or_create(request)
        ctx.route_name = route_name
        ctx.project_uuid = project_uuid
        ctx.project_name = project_name
        return project_uuid

    def route_agents(
        self, request: Request, project_name: str, route_name: str
    ) -> list[A2aAgent]:
        """Return the route's agents; raise a 404 if it exposes none."""
        _, agents = self._route(request, project_name, route_name)
        return agents

    def route_agent(
        self, request: Request, project_name: str, route_name: str, agent_id: str
    ) -> A2aAgent:
        """Return the route's agent ``agent_id``; raise a 404 if the route does
        not expose it.
        """
        _, agent = self._route_agent(request, project_name, route_name, agent_id)
        return agent

    def authorized(
        self,
        request: Request,
        *,
        request_uuid: str,
        project_name: str,
        route_name: str,
        agent_id: str,
        key_details: KeyDetails,
        max_hops: int | None,
    ) -> A2aAuthorizedRequest:
        """Return what admission established, with the route's agent the
        request is for, for :meth:`dispatch`. ``max_hops`` is the route's hop
        limit, if it sets one.
        """
        entry, agent = self._route_agent(request, project_name, route_name, agent_id)
        return A2aAuthorizedRequest(
            request_uuid=request_uuid,
            project_name=project_name,
            project_uuid=str(entry.uuid),
            route_name=route_name,
            route_key=f'{project_name}/{route_name}',
            key_details=key_details,
            agent=agent,
            max_hops=max_hops or DEFAULT_A2A_MAX_HOPS,
        )

    async def refuse(
        self,
        request: Request,
        error: AppError,
        *,
        request_uuid: str,
        project_name: str,
        route_name: str,
        agent_id: str,
    ) -> A2aDispatchResult:
        """Answer a request admission refused, recording what it asked under
        the caller's identity if both the key and the route are known.

        A refusal is a JSON-RPC error over HTTP 200, with the request's id,
        as A2A clients expect every answer of a JSON-RPC endpoint.
        """
        logger.warning('A2A request refused: %s', error.log_message)
        call = self._refused_call(
            request, request_uuid, project_name, route_name, agent_id
        )
        try:
            body = json.loads(await request.body())
        except ValueError:
            body = None
        method = body.get('method') if isinstance(body, dict) else None
        if isinstance(body, dict) and isinstance(method, str):
            params = body.get('params')
            call.method = method
            call.task_id = (
                a2a_jsonrpc.referenced_task_id(
                    method, params if isinstance(params, dict) else {}
                )
                or ''
            )
        return self._refusal(
            request,
            call,
            a2a_jsonrpc.request_id_of(body),
            jsonrpc.INVALID_REQUEST,
            error.client_message,
            _denied(error),
        )

    async def dispatch(
        self, request: Request, authorized: A2aAuthorizedRequest
    ) -> A2aDispatchResult:
        """Proxy the request's JSON-RPC message to the authorized agent;
        record the call, once it is answered.
        """
        agent = authorized.agent
        call = A2aCall(authorized.event_envelope(), agent=agent.agent_id)
        raw_body = await request.body()
        try:
            body = json.loads(raw_body)
        except ValueError:
            return self._refusal(
                request, call, None, jsonrpc.PARSE_ERROR, 'Parse error', 'invalid'
            )
        request_id = a2a_jsonrpc.request_id_of(body)
        method = body.get('method') if isinstance(body, dict) else None
        if not isinstance(method, str):
            return self._refusal(
                request,
                call,
                request_id,
                jsonrpc.INVALID_REQUEST,
                'Invalid Request',
                'invalid',
            )
        call.method = method
        params = body.get('params')
        if not isinstance(params, dict):
            params = {}
        set_a2a_attributes(method=method, agent=agent.agent_id)

        # Hop counting is cooperative: it only works if agents propagate the
        # header on their own calls through the gateway.
        try:
            received = int(request.headers.get(HOPS_HEADER) or 0)
        except ValueError:
            received = -1
        if received < 0:
            return self._refusal(
                request,
                call,
                request_id,
                jsonrpc.INVALID_REQUEST,
                'Invalid X-RB-A2A-Hops header',
                'invalid',
            )
        hops = received + 1
        call.hops = hops
        set_a2a_attributes(hops=hops)
        if hops > authorized.max_hops:
            return self._refusal(
                request,
                call,
                request_id,
                a2a_jsonrpc.HOP_LIMIT_EXCEEDED,
                f'A2A hop limit exceeded (max_hops={authorized.max_hops})',
                'hop_limit',
            )

        task_id = a2a_jsonrpc.referenced_task_id(method, params)
        if task_id is not None:
            call.task_id = task_id
            set_a2a_attributes(task_id=task_id)
        project_uuid = UUID(authorized.project_uuid)
        owner = authorized.task_owner()
        statuses = _TaskStatuses(
            self._task_dao,
            project_uuid,
            authorized.route_name,
            agent.agent_id,
            task_id if method in a2a_jsonrpc.SEND_METHODS else None,
        )

        async def record(payload: Any) -> None:
            """Record what the agent answered: the whole answer, or one event."""
            if not isinstance(payload, dict):
                return
            error = payload.get('error')
            if isinstance(error, dict):
                message = error.get('message')
                self._failed(
                    request,
                    call,
                    error.get('code'),
                    message if isinstance(message, str) else 'JSON-RPC error',
                )
                set_a2a_attributes(error_code=call.error_code)
                record_error(call.error)
            if method not in a2a_jsonrpc.TASK_RESULT_METHODS:
                return
            for update in a2a_jsonrpc.task_updates(payload.get('result')):
                set_a2a_attributes(
                    task_id=update.task_id,
                    context_id=update.context_id,
                    state=update.state,
                )
                call.task_id = call.task_id or update.task_id
                call.context_id = update.context_id or call.context_id
                call.state = update.state or call.state
                for state, observed_at in await statuses.observe(update):
                    self._record_task_status(call, update, state, observed_at)
                await self._task_dao.upsert(
                    project_uuid,
                    authorized.route_name,
                    agent.agent_id,
                    update,
                    owner,
                    hops,
                )

        set_operation_category(OperationCategory.INVOCATION)
        try:
            answer = await self._upstream_client.send(
                agent,
                body,
                content=raw_body,
                client_headers=request.headers,
                client_query=request.query_params.multi_items(),
                hops=hops,
                on_payload=record,
            )
        except A2aUpstreamError as e:
            return self._refusal(
                request, call, request_id, e.code, e.message, 'upstream_unreachable'
            )
        if isinstance(answer, A2aUpstreamStream):
            return self._relay(request, call, answer)
        self._record_outcome(call)
        self._record_invocation(call)
        content = answer.content
        if method in a2a_jsonrpc.EXTENDED_CARD_METHODS:
            content = self._gateway_card(request, authorized, answer.payload, content)
        return A2aDispatchResult(
            status_code=answer.status_code,
            content=content,
            media_type=answer.media_type,
            headers=answer.headers,
        )

    async def tasks(
        self,
        request: Request,
        *,
        project_name: str,
        route_name: str,
        key_details: KeyDetails,
    ) -> A2aRouteTasksDTO:
        """Return the tasks a key created on a route."""
        entry, _ = self._route(request, project_name, route_name)
        rows = await self._task_dao.list_by_owner(
            entry.uuid, route_name, UUID(key_details.api_key_uuid)
        )
        return A2aRouteTasksDTO(
            tasks=[
                A2aRouteTaskDTO(
                    id=row.task_id,
                    agent=row.agent_id,
                    context_id=row.context_id,
                    state=row.state,
                    hops=row.hops,
                    created_at=row.created_at.isoformat(),
                    updated_at=row.updated_at.isoformat(),
                )
                for row in rows
            ]
        )

    @staticmethod
    def _route(
        request: Request, project_name: str, route_name: str
    ) -> tuple[ProjectEntry, list[A2aAgent]]:
        """Return the project and the route's agents; raise a 404 if the route
        exposes none.
        """
        entry = _project_entry(request, project_name)
        agents = entry.config.get_route_a2a_agents(route_name) if entry else []
        if entry is None or not agents:
            raise A2aError(
                f"No A2A agents on '{project_name}/{route_name}'",
                404,
                code='a2a_route_not_found',
            )
        return entry, agents

    @classmethod
    def _route_agent(
        cls, request: Request, project_name: str, route_name: str, agent_id: str
    ) -> tuple[ProjectEntry, A2aAgent]:
        entry, agents = cls._route(request, project_name, route_name)
        agent = next((a for a in agents if a.agent_id == agent_id), None)
        if agent is None:
            raise A2aError(
                f"Unknown agent '{agent_id}' on '{project_name}/{route_name}'",
                404,
                code='a2a_agent_not_found',
            )
        return entry, agent

    @staticmethod
    def _gateway_card(
        request: Request,
        authorized: A2aAuthorizedRequest,
        payload: Any,
        content: bytes,
    ) -> bytes:
        """Return the agent's extended card answer pointed at the gateway, as
        its public card is: a client replaces the public card with it. An
        answer without a card (a JSON-RPC error) is relayed as it is.
        """
        if not isinstance(payload, dict) or not isinstance(payload.get('result'), dict):
            return content
        rpc_url = agent_rpc_url(
            str(request.base_url),
            authorized.project_name,
            authorized.route_name,
            authorized.agent.agent_id,
        )
        card = rewrite_card(payload['result'], rpc_url)
        return json.dumps({**payload, 'result': card}).encode()

    @staticmethod
    def _refused_call(
        request: Request,
        request_uuid: str,
        project_name: str,
        route_name: str,
        agent_id: str,
    ) -> A2aCall:
        """Return a call admission refused, with its event envelope if the
        caller authenticated and the project configures the route.
        """
        ctx = RequestEventContext.get_or_create(request)
        entry = _project_entry(request, project_name)
        if (
            entry is None
            or route_name not in entry.config.routes
            or not ctx.api_key_uuid
        ):
            return A2aCall(None)
        identity = RequestIdentity(
            request_uuid=request_uuid,
            route_name=route_name,
            api_key_uuid=ctx.api_key_uuid,
            api_key_name=ctx.api_key_name,
            group_uuid=ctx.group_uuid,
            group_name=ctx.group_name,
            project_uuid=str(entry.uuid),
            project_name=project_name,
        )
        # The agent id as MCP records a server: only if the route has it.
        agents = entry.config.get_route_a2a_agents(route_name)
        known = any(agent.agent_id == agent_id for agent in agents)
        return A2aCall(identity.event_fields(), agent=agent_id if known else '')

    def _refusal(
        self,
        request: Request,
        call: A2aCall,
        request_id: jsonrpc.RequestId | None,
        code: int,
        message: str,
        denied: str,
    ) -> A2aDispatchResult:
        """Refuse a call gateway-side: a JSON-RPC error over HTTP 200.
        ``denied`` names the check that refused it.
        """
        call.denied = denied
        self._failed(request, call, code, message)
        self._record_outcome(call)
        self._record_invocation(call)
        return A2aDispatchResult(
            payload=jsonrpc.error_message(request_id, code, message)
        )

    def _relay(
        self, request: Request, call: A2aCall, stream: A2aUpstreamStream
    ) -> A2aDispatchResult:
        """Relay the agent's stream; record the call once it is over, however
        it ends.
        """
        ctx = RequestEventContext.get(request)
        if ctx:
            ctx.is_streaming = True
        stream.body_iterator = self._then_record_outcome(stream.body_iterator, call)

        async def record_invocation() -> None:
            self._record_invocation(call)

        stream.when_sent(record_invocation)
        return A2aDispatchResult(
            status_code=stream.status_code,
            media_type='text/event-stream',
            headers={**stream.headers, **SSE_HEADERS},
            stream=stream,
        )

    @staticmethod
    def _failed(request: Request, call: A2aCall, code: object, message: str) -> None:
        """Record that the call was answered with a JSON-RPC error over HTTP
        200: the REQUEST event reads it back to record the call as an error,
        as MCP's are.
        """
        call.error = message
        call.error_code = code if isinstance(code, int) else None
        ctx = RequestEventContext.get(request)
        if ctx:
            ctx.error_type = 'a2a_jsonrpc_error'
            ctx.error_code = None if code is None else str(code)

    @staticmethod
    def _record_outcome(call: A2aCall) -> None:
        """Record on the current span, the request's, how the call ended."""
        set_a2a_attributes(
            task_id=call.task_id or None,
            context_id=call.context_id or None,
            state=call.state or None,
            denied=call.denied or None,
            error_code=call.error_code,
        )
        if call.error:
            record_error(call.error)

    @classmethod
    async def _then_record_outcome(
        cls, body: AsyncIterable[bytes], call: A2aCall
    ) -> AsyncGenerator[bytes]:
        """Relay ``body``, then record how the call ended on the request's
        span.

        The agent call's span is the current one while its stream is read:
        it is the request's again once the stream is over.
        """
        async for chunk in body:
            yield chunk
        cls._record_outcome(call)

    @staticmethod
    def _record_invocation(call: A2aCall) -> None:
        """Report the call to the events pipeline, once it is answered.

        Never raises: recording usage must not be able to fail an A2A call.
        """
        if call.envelope is None:
            return
        try:
            emit_event(
                A2aInvocationEventPayload(
                    **call.envelope,
                    event_type=EventType.A2A_INVOCATION,
                    value=1.0,
                    a2a_method=call.method,
                    a2a_agent=call.agent,
                    a2a_task_id=call.task_id,
                    a2a_context_id=call.context_id,
                    a2a_state=call.state,
                    a2a_hops=call.hops,
                    a2a_denied=call.denied,
                )
            )
        except Exception:
            logger.exception('Failed to record A2A %s invocation', call.method)

    @staticmethod
    def _record_task_status(
        call: A2aCall, update: A2aTaskUpdate, state: str, observed_at: datetime
    ) -> None:
        """Report that the task of ``update`` entered ``state`` during the
        call, at ``observed_at``.

        Never raises, as :meth:`_record_invocation`.
        """
        if call.envelope is None:
            return
        try:
            emit_event(
                A2aTaskStatusEventPayload(
                    **call.envelope,
                    event_type=EventType.A2A_TASK_STATUS,
                    value=1.0,
                    a2a_method=call.method,
                    a2a_agent=call.agent,
                    a2a_task_id=update.task_id,
                    a2a_context_id=update.context_id or '',
                    a2a_state=state,
                    a2a_hops=call.hops,
                    observed_at=observed_at,
                )
            )
        except Exception:
            logger.exception('Failed to record A2A task %s status', update.task_id)
