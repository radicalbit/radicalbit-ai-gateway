"""A2A test helpers shared by the tests of the A2A endpoints and of their
traces.

A test serves the A2A router of project ``proj`` on an app of its own
(``Gateway``), in front of fake upstream agents served in-process
(``FakeAgent``), or of an agent a test scripts with ``httpx.MockTransport``.
"""

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
import httpx
from starlette.types import Message
from typing_extensions import override

from tests.common.gateway_harness import build_routes
from tests.common.request_uuid import StampRequestUuid

from radicalbit_ai_gateway.a2a_proxy.upstream_client import A2aUpstreamClient
from radicalbit_ai_gateway.db.dao.a2a_task_dao import A2aTaskDAO
from radicalbit_ai_gateway.db.dao.project_budget_limit_dao import ProjectBudgetLimitDAO
from radicalbit_ai_gateway.db.tables.a2a_task_table import A2aTask
from radicalbit_ai_gateway.endpoints.a2a.route import A2aRoute
from radicalbit_ai_gateway.endpoints.common.admission import Admission
from radicalbit_ai_gateway.middleware.exception_handlers import add_exception_handler
from radicalbit_ai_gateway.middleware.request_event_middleware import (
    RequestEventMiddleware,
)
from radicalbit_ai_gateway.models.a2a_task import A2aTaskOwner, A2aTaskUpdate
from radicalbit_ai_gateway.models.auth_dto import KeyDetails
from radicalbit_ai_gateway.models.event_type import EventType
from radicalbit_ai_gateway.models.gateway_config import GatewayConfig
from radicalbit_ai_gateway.models.project_entry import ProjectEntry
from radicalbit_ai_gateway.services.a2a_catalog_service import A2aCatalogService
from radicalbit_ai_gateway.services.a2a_service import A2aService
from radicalbit_ai_gateway.services.group_service import GroupService
from radicalbit_ai_gateway.utils.exceptions import (
    A2aError,
    ApiKeyError,
    InvalidApiKey,
    a2a_exception_handler,
    api_key_exception_handler,
)

EVENTS_PROCESSOR = 'radicalbit_ai_gateway.events.events_processor'

PROJECT_UUID = uuid.uuid4()
ROUTE = 'agents'
BASE = f'/proj/{ROUTE}/a2a'
PATH = f'{BASE}/agents/indexer'

SUBMITTED = 'TASK_STATE_SUBMITTED'
WORKING = 'TASK_STATE_WORKING'
INPUT_REQUIRED = 'TASK_STATE_INPUT_REQUIRED'
COMPLETED = 'TASK_STATE_COMPLETED'


def _key(name: str) -> KeyDetails:
    return KeyDetails(
        api_key_uuid=str(uuid.uuid4()),
        api_key_name=name,
        group_uuid=str(uuid.uuid4()),
        group_name='team',
        hashed_api_key='hashed',
    )


KEYS = {'key-workflow': _key('workflow'), 'key-other': _key('other')}
WORKFLOW = {'Authorization': 'Bearer key-workflow', 'A2A-Version': '1.0'}
OTHER = {'Authorization': 'Bearer key-other', 'A2A-Version': '1.0'}


def gateway_config(agents_route: dict[str, Any] | None = None) -> GatewayConfig:
    """Return the project's config; ``agents_route`` adds to the agents
    route's.
    """
    return GatewayConfig.model_validate(
        {
            'chat_models': [
                {
                    'model_id': 'm1',
                    'model': 'openai/gpt-4o',
                    'credentials': {'api_key': 'k'},
                }
            ],
            # The routes cache in memory: the tests build no Redis client.
            'cache': {'redis_host': 'localhost', 'redis_port': 6379},
            'a2a_agents': [
                {
                    'agent_id': 'indexer',
                    'url': 'http://indexer.test',
                    'headers': {'X-Agent-Key': 'agent-secret'},
                },
                {'agent_id': 'pdf-generator', 'url': 'http://pdf.test'},
                {'agent_id': 'ghost', 'url': 'http://down.test'},
            ],
            'routes': {
                ROUTE: {
                    'a2a_agents': ['indexer', 'pdf-generator', 'ghost'],
                    **(agents_route or {}),
                },
                'other': {'chat_models': ['m1'], 'a2a_agents': ['pdf-generator']},
                'bare': {'chat_models': ['m1']},
            },
        }
    )


SKILLS = {
    'indexer.test': {
        'id': 'build-index',
        'name': 'Build index',
        'description': 'Index contracts',
        'tags': ['index', 'contracts'],
    },
    'pdf.test': {
        'id': 'render-pdf',
        'name': 'Render PDF',
        'description': 'Render a report',
        'tags': ['pdf', 'report'],
    },
}


class InMemoryA2aTaskDAO(A2aTaskDAO):
    """A2aTaskDAO on a dict: the same semantics, no Postgres."""

    def __init__(self) -> None:
        self.rows: dict[tuple[uuid.UUID, str, str, str], A2aTask] = {}
        self.fail_upserts = False

    @override
    async def get(
        self, project_uuid: uuid.UUID, route_name: str, agent_id: str, task_id: str
    ) -> A2aTask | None:
        return self.rows.get((project_uuid, route_name, agent_id, task_id))

    @override
    async def upsert(
        self,
        project_uuid: uuid.UUID,
        route_name: str,
        agent_id: str,
        update: A2aTaskUpdate,
        owner: A2aTaskOwner,
        hops: int,
    ) -> None:
        if self.fail_upserts:
            raise RuntimeError('store down')
        now = datetime.now(tz=UTC)
        key = (project_uuid, route_name, agent_id, update.task_id)
        row = self.rows.get(key)
        if row is None:
            self.rows[key] = A2aTask(
                project_uuid=project_uuid,
                route_name=route_name,
                agent_id=agent_id,
                task_id=update.task_id,
                context_id=update.context_id,
                state=update.state,
                owner_key_uuid=owner.key_uuid,
                owner_group_uuid=owner.group_uuid,
                hops=hops,
                created_at=now,
                updated_at=now,
            )
            return
        row.context_id = update.context_id or row.context_id
        row.state = update.state or row.state
        row.updated_at = now

    @override
    async def list_by_owner(
        self,
        project_uuid: uuid.UUID,
        route_name: str,
        owner_key_uuid: uuid.UUID,
        agent_id: str | None = None,
    ) -> list[A2aTask]:
        return [
            row
            for row in self.rows.values()
            if row.project_uuid == project_uuid
            and row.route_name == route_name
            and row.owner_key_uuid == owner_key_uuid
            and agent_id in (None, row.agent_id)
        ]


def status_update(task_id: str, context_id: str, state: str) -> dict[str, Any]:
    return {
        'statusUpdate': {
            'taskId': task_id,
            'contextId': context_id,
            'status': {'state': state},
        }
    }


def task_result(state: str) -> dict[str, Any]:
    """Return a SendMessage result: task t1 in ``state``."""
    return {'task': {'id': 't1', 'contextId': 'c1', 'status': {'state': state}}}


def sse_frame(rid: Any, result: dict[str, Any], newline: str = '\n') -> bytes:
    data = json.dumps({'jsonrpc': '2.0', 'id': rid, 'result': result})
    return f'data: {data}{newline}{newline}'.encode()


def rpc(method: str, params: dict[str, Any], rid: Any = 1) -> dict[str, Any]:
    return {'jsonrpc': '2.0', 'id': rid, 'method': method, 'params': params}


def send_params(task_id: str | None = None) -> dict[str, Any]:
    message: dict[str, Any] = {
        'messageId': str(uuid.uuid4()),
        'role': 'ROLE_USER',
        'parts': [{'text': 'hi'}],
    }
    if task_id:
        message['taskId'] = task_id
    return {'message': message}


def error(rid: Any, code: int, message: str) -> dict[str, Any]:
    return {'jsonrpc': '2.0', 'id': rid, 'error': {'code': code, 'message': message}}


class FakeAgent:
    """One ASGI app serving every fake agent; the Host header says which one."""

    def __init__(self) -> None:
        self.calls: list[tuple[str | None, str, dict[str, str]]] = []
        self.tasks: dict[str, dict[str, Any]] = {}
        self.app = FastAPI()
        self.app.get('/.well-known/agent-card.json')(self.card)
        self.app.post('/')(self.rpc)

    async def card(self, request: Request) -> dict[str, Any]:
        host = request.url.hostname or ''
        return {
            'name': host,
            'version': '1.0.0',
            'supportedInterfaces': [
                {
                    'url': f'http://{host}/',
                    'protocolBinding': 'JSONRPC',
                    'protocolVersion': '1.0',
                },
                {
                    'url': f'{host}:50051',
                    'protocolBinding': 'GRPC',
                    'protocolVersion': '1.0',
                },
            ],
            'capabilities': {'streaming': True},
            'securitySchemes': {
                'upstream': {
                    'apiKeySecurityScheme': {'name': 'X-Key', 'location': 'header'}
                }
            },
            'securityRequirements': [{'schemes': {'upstream': {}}}],
            'signatures': [{'protected': 'x', 'signature': 'y'}],
            'skills': [SKILLS[host]],
        }

    def _task(self, task_id: str, context_id: str, state: str) -> dict[str, Any]:
        task = {'id': task_id, 'contextId': context_id, 'status': {'state': state}}
        self.tasks[task_id] = task
        return task

    async def rpc(self, request: Request) -> Any:
        body = await request.json()
        method, params, rid = body['method'], body.get('params', {}), body.get('id')
        self.calls.append((request.url.hostname, method, dict(request.headers)))

        def ok(result: Any) -> JSONResponse:
            return JSONResponse({'jsonrpc': '2.0', 'id': rid, 'result': result})

        def not_found() -> JSONResponse:
            return JSONResponse(error(rid, -32001, 'Task not found'))

        if method == 'SendMessage':
            task_id = params['message'].get('taskId')
            if task_id:
                if task_id not in self.tasks:
                    return not_found()
                self.tasks[task_id]['status'] = {'state': COMPLETED}
                return ok({'task': self.tasks[task_id]})
            task = self._task(str(uuid.uuid4()), str(uuid.uuid4()), WORKING)
            return ok({'task': task})
        if method == 'GetTask':
            task = self.tasks.get(params['id'])
            return ok(task) if task else not_found()
        if method == 'GetExtendedAgentCard':
            return ok(await self.card(request))
        if method == 'ListTasks':
            tasks = list(self.tasks.values())
            return ok({'tasks': tasks, 'pageSize': 50, 'totalSize': len(tasks)})
        if method == 'SendStreamingMessage':
            return StreamingResponse(self._stream(rid), media_type='text/event-stream')
        return JSONResponse(error(rid, -32601, 'Method not found'))

    async def _stream(self, rid: Any) -> AsyncIterator[bytes]:
        task_id, ctx = str(uuid.uuid4()), str(uuid.uuid4())
        self._task(task_id, ctx, SUBMITTED)
        events = [
            {'task': {'id': task_id, 'contextId': ctx, 'status': {'state': SUBMITTED}}},
            status_update(task_id, ctx, WORKING),
            {
                'artifactUpdate': {
                    'taskId': task_id,
                    'contextId': ctx,
                    'artifact': {'artifactId': 'a', 'parts': []},
                }
            },
            status_update(task_id, ctx, INPUT_REQUIRED),
        ]
        wire = b''.join(sse_frame(rid, event, '\r\n') for event in events)
        # Odd-sized chunks, so events straddle chunk boundaries.
        for i in range(0, len(wire), 37):
            yield wire[i : i + 37]
            await asyncio.sleep(0)


class Router(httpx.AsyncBaseTransport):
    """Routes to the fake agent; ``down.test`` refuses connections."""

    def __init__(self, fake: FakeAgent) -> None:
        self._asgi = httpx.ASGITransport(app=fake.app)

    @override
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == 'down.test':
            raise httpx.ConnectError('connection refused', request=request)
        return await self._asgi.handle_async_request(request)


class GatedStream(httpx.AsyncByteStream):
    """Yields one event, waits for the gate, then ends or breaks."""

    def __init__(self, gate: asyncio.Event, fail: bool = False) -> None:
        self.gate = gate
        self.fail = fail
        self.closed = False

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield sse_frame(1, status_update('t1', 'c1', WORKING))
        await self.gate.wait()
        if self.fail:
            raise httpx.ReadError('upstream went away')
        yield sse_frame(1, status_update('t1', 'c1', COMPLETED))

    @override
    async def aclose(self) -> None:
        self.closed = True


async def _validate_token(token: str) -> KeyDetails:
    if token not in KEYS:
        raise InvalidApiKey('Invalid API key')
    return KEYS[token]


class Gateway:
    """The A2A router of project ``proj``, served on an app of its own in
    front of ``transport`` (by default, the fake agents).

    ``agents_route`` adds to the agents route's config (its hop limit, its
    rate limiting). ``request_events`` serves it behind RequestEventMiddleware;
    otherwise only the request_uuid stamping is stood in for.
    """

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        key_bound: bool = True,
        agents_route: dict[str, Any] | None = None,
        request_events: bool = False,
        project_budget_limit_dao: MagicMock | None = None,
    ) -> None:
        self.fake = FakeAgent()
        self.dao = InMemoryA2aTaskDAO()
        self.group_service = MagicMock(spec_set=GroupService)
        self.group_service.check_key_uuid_for_route.return_value = key_bound
        if project_budget_limit_dao is None:
            project_budget_limit_dao = MagicMock(spec_set=ProjectBudgetLimitDAO)
            project_budget_limit_dao.get_by_project_uuid.return_value = []
        transport = transport or Router(self.fake)

        def http_client() -> httpx.AsyncClient:
            return httpx.AsyncClient(transport=transport)

        upstream_client = A2aUpstreamClient(http_client_factory=http_client)
        app = FastAPI()
        app.include_router(
            A2aRoute.get_a2a_router(
                A2aService(self.dao, upstream_client),
                A2aCatalogService(upstream_client),
                Admission(self.group_service, project_budget_limit_dao),
            )
        )
        add_exception_handler(app, A2aError, a2a_exception_handler)
        add_exception_handler(app, ApiKeyError, api_key_exception_handler)
        config = gateway_config(agents_route)
        app.state.project_configs = {
            'proj': ProjectEntry(uuid=PROJECT_UUID, config=config)
        }
        app.state.routes = build_routes(config, project_uuid=str(PROJECT_UUID))
        app.state.token_validator = SimpleNamespace(
            validate_token=AsyncMock(side_effect=_validate_token)
        )
        if request_events:
            app.add_middleware(RequestEventMiddleware)
        else:
            app.add_middleware(StampRequestUuid, value=str(uuid.uuid4()))
        self.app = app
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url='http://gw.test'
        )

    async def rpc(
        self,
        method: str,
        params: dict[str, Any],
        headers: dict[str, str] = WORKFLOW,
        rid: Any = 1,
        agent: str = 'indexer',
    ) -> httpx.Response:
        return await self.client.post(
            f'{BASE}/agents/{agent}', json=rpc(method, params, rid), headers=headers
        )

    async def create_task(self, agent: str = 'indexer') -> str:
        res = await self.rpc('SendMessage', send_params(), agent=agent)
        task_id = res.json()['result']['task']['id']
        assert isinstance(task_id, str)
        return task_id

    async def tasks(self, headers: dict[str, str] = WORKFLOW) -> list[dict[str, Any]]:
        res = await self.client.get(f'{BASE}/tasks', headers=headers)
        assert res.status_code == 200
        return res.json()['tasks']


def agent_answering(
    handler: Callable[[httpx.Request], Any],
) -> Gateway:
    """Return a gateway in front of an agent that ``handler`` scripts."""
    return Gateway(transport=httpx.MockTransport(handler))


def streaming_gateway(stream: httpx.AsyncByteStream) -> Gateway:
    """Return a gateway in front of an agent that answers with ``stream``."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={'content-type': 'text/event-stream'}, stream=stream
        )

    return agent_answering(handler)


def sse_gateway(*results: dict[str, Any]) -> Gateway:
    """Return a gateway in front of an agent that streams ``results``, one
    SSE event each.
    """
    wire = b''.join(sse_frame(1, result) for result in results)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={'content-type': 'text/event-stream'}, content=wire
        )

    return agent_answering(handler)


async def store_waiting_task(gateway: Gateway) -> None:
    """Store task t1 as the gateway last saw it: waiting for input."""
    key = KEYS['key-workflow']
    await gateway.dao.upsert(
        PROJECT_UUID,
        ROUTE,
        'indexer',
        A2aTaskUpdate('t1', 'c1', INPUT_REQUIRED),
        A2aTaskOwner(uuid.UUID(key.api_key_uuid), uuid.UUID(key.group_uuid)),
        1,
    )


async def call_asgi_streaming(
    app: FastAPI, on_chunk: Callable[[], None]
) -> list[bytes]:
    """Stream a SendStreamingMessage, driving the app at the ASGI level:
    httpx's ASGITransport buffers responses. The client never leaves.
    """
    body = json.dumps(rpc('SendStreamingMessage', send_params())).encode()
    scope = {
        'type': 'http',
        'asgi': {'version': '3.0', 'spec_version': '2.4'},
        'http_version': '1.1',
        'method': 'POST',
        'scheme': 'http',
        'path': PATH,
        'raw_path': PATH.encode(),
        'query_string': b'',
        'root_path': '',
        'server': ('gw.test', 80),
        'client': ('127.0.0.1', 1),
        'headers': [
            (b'host', b'gw.test'),
            (b'authorization', b'Bearer key-workflow'),
            (b'content-type', b'application/json'),
            (b'a2a-version', b'1.0'),
        ],
    }
    received = asyncio.Event()
    chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        if not received.is_set():
            received.set()
            return {'type': 'http.request', 'body': body, 'more_body': False}
        await asyncio.Event().wait()  # the client never leaves
        return {'type': 'http.disconnect'}

    async def send(message: Message) -> None:
        if message['type'] == 'http.response.body' and message.get('body'):
            chunks.append(message['body'])
            on_chunk()

    await asyncio.wait_for(app(scope, receive, send), timeout=5)
    return chunks


async def leave_mid_stream(app: FastAPI) -> None:
    """Stream a SendStreamingMessage and leave once its first chunk arrived."""
    first_chunk = asyncio.Event()
    task = asyncio.create_task(call_asgi_streaming(app, first_chunk.set))
    await asyncio.wait_for(first_chunk.wait(), timeout=5)
    task.cancel()  # the server cancels the request when its client leaves
    try:
        await task
    except asyncio.CancelledError:
        return
    raise AssertionError('the stream ended before its client left')


def a2a_events(recorded: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in recorded if e['EVENT_TYPE'] is EventType.A2A_INVOCATION]


def a2a_columns(event: dict[str, Any]) -> dict[str, Any]:
    """Return the A2A columns of an event, by their short names."""
    return {k[4:].lower(): v for k, v in event.items() if k.startswith('A2A_')}


def status_events(recorded: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in recorded if e['EVENT_TYPE'] is EventType.A2A_TASK_STATUS_CHANGE]


def journey(recorded: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """Return the task, state and method of each state change recorded."""
    return [
        (e['A2A_TASK_ID'], e['A2A_STATE'], e['A2A_METHOD'])
        for e in status_events(recorded)
    ]
