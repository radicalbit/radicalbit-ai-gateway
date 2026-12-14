"""The A2A endpoints against a fake upstream agent served in-process."""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime, timedelta
import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
import httpx
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.trace import StatusCode
import pytest
from starlette.types import Message
from typing_extensions import override

from tests.common.gateway_harness import build_routes

from radicalbit_ai_gateway.a2a_proxy.sse import SseDataParser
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
from radicalbit_ai_gateway.models.event_payload import RequestEventPayload
from radicalbit_ai_gateway.models.event_type import EventType
from radicalbit_ai_gateway.models.gateway_config import GatewayConfig
from radicalbit_ai_gateway.models.project_entry import ProjectEntry
from radicalbit_ai_gateway.models.request_event_type import RequestStatus, RequestType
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

PROJECT_UUID = uuid.uuid4()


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
BASE = '/proj/agents/a2a'

CONFIG = {
    'chat_models': [
        {'model_id': 'm1', 'model': 'openai/gpt-4o', 'credentials': {'api_key': 'k'}}
    ],
    # The routes cache in memory: the tests build no Redis client.
    'cache': {'redis_host': 'localhost', 'redis_port': 6379},
    'a2a_agents': [
        {
            'alias': 'indexer',
            'url': 'http://indexer.test',
            'headers': {'X-Agent-Key': 'agent-secret'},
        },
        {'alias': 'pdf-generator', 'url': 'http://pdf.test'},
        {'alias': 'ghost', 'url': 'http://down.test'},
    ],
    'routes': {
        'agents': {'a2a_agents': ['indexer', 'pdf-generator', 'ghost']},
        'other': {'chat_models': ['m1'], 'a2a_agents': ['pdf-generator']},
        'bare': {'chat_models': ['m1']},
    },
}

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
        self, project_uuid: uuid.UUID, route_name: str, agent_alias: str, task_id: str
    ) -> A2aTask | None:
        return self.rows.get((project_uuid, route_name, agent_alias, task_id))

    @override
    async def upsert(
        self,
        project_uuid: uuid.UUID,
        route_name: str,
        agent_alias: str,
        update: A2aTaskUpdate,
        owner: A2aTaskOwner,
        hops: int,
    ) -> None:
        if self.fail_upserts:
            raise RuntimeError('store down')
        now = datetime.now(tz=UTC)
        key = (project_uuid, route_name, agent_alias, update.task_id)
        row = self.rows.get(key)
        if row is None:
            self.rows[key] = A2aTask(
                project_uuid=project_uuid,
                route_name=route_name,
                agent_alias=agent_alias,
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
        agent_alias: str | None = None,
    ) -> list[A2aTask]:
        return [
            row
            for row in self.rows.values()
            if row.project_uuid == project_uuid
            and row.route_name == route_name
            and row.owner_key_uuid == owner_key_uuid
            and agent_alias in (None, row.agent_alias)
        ]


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
            error = {'code': -32001, 'message': 'Task not found'}
            return JSONResponse({'jsonrpc': '2.0', 'id': rid, 'error': error})

        if method == 'SendMessage':
            task_id = params['message'].get('taskId')
            if task_id:
                if task_id not in self.tasks:
                    return not_found()
                self.tasks[task_id]['status'] = {'state': 'TASK_STATE_COMPLETED'}
                return ok({'task': self.tasks[task_id]})
            task = self._task(
                str(uuid.uuid4()), str(uuid.uuid4()), 'TASK_STATE_WORKING'
            )
            return ok({'task': task})
        if method == 'GetTask':
            task = self.tasks.get(params['id'])
            return ok(task) if task else not_found()
        if method == 'ListTasks':
            tasks = list(self.tasks.values())
            return ok({'tasks': tasks, 'pageSize': 50, 'totalSize': len(tasks)})
        if method == 'SendStreamingMessage':
            return StreamingResponse(self._stream(rid), media_type='text/event-stream')
        error = {'code': -32601, 'message': 'Method not found'}
        return JSONResponse({'jsonrpc': '2.0', 'id': rid, 'error': error})

    async def _stream(self, rid: Any) -> AsyncIterator[bytes]:
        task_id, ctx = str(uuid.uuid4()), str(uuid.uuid4())
        self._task(task_id, ctx, 'TASK_STATE_SUBMITTED')
        events = [
            {
                'task': {
                    'id': task_id,
                    'contextId': ctx,
                    'status': {'state': 'TASK_STATE_SUBMITTED'},
                }
            },
            _status_update(task_id, ctx, 'TASK_STATE_WORKING'),
            {
                'artifactUpdate': {
                    'taskId': task_id,
                    'contextId': ctx,
                    'artifact': {'artifactId': 'a', 'parts': []},
                }
            },
            _status_update(task_id, ctx, 'TASK_STATE_INPUT_REQUIRED'),
        ]
        wire = b''.join(_sse_frame(rid, event, '\r\n') for event in events)
        # Odd-sized chunks, so events straddle chunk boundaries.
        for i in range(0, len(wire), 37):
            yield wire[i : i + 37]
            await asyncio.sleep(0)


def _status_update(task_id: str, context_id: str, state: str) -> dict[str, Any]:
    return {
        'statusUpdate': {
            'taskId': task_id,
            'contextId': context_id,
            'status': {'state': state},
        }
    }


def _sse_frame(rid: Any, result: dict[str, Any], newline: str = '\n') -> bytes:
    data = json.dumps({'jsonrpc': '2.0', 'id': rid, 'result': result})
    return f'data: {data}{newline}{newline}'.encode()


class Router(httpx.AsyncBaseTransport):
    """Routes to the fake agent; ``down.test`` refuses connections."""

    def __init__(self, fake: FakeAgent) -> None:
        self._asgi = httpx.ASGITransport(app=fake.app)

    @override
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == 'down.test':
            raise httpx.ConnectError('connection refused', request=request)
        return await self._asgi.handle_async_request(request)


class _StampRequestUuid:
    """Pure-ASGI stand-in for RequestEventMiddleware's request_uuid stamping."""

    def __init__(self, app, value: str):
        self.app = app
        self.value = value

    async def __call__(self, scope, receive, send):
        scope.setdefault('state', {})['request_uuid'] = self.value
        await self.app(scope, receive, send)


async def _validate_token(token: str) -> KeyDetails:
    if token not in KEYS:
        raise InvalidApiKey('Invalid API key')
    return KEYS[token]


def _make_app(
    transport: httpx.AsyncBaseTransport,
    dao: InMemoryA2aTaskDAO,
    *,
    key_bound: bool = True,
    config: dict[str, Any] | None = None,
    request_events: bool = False,
) -> tuple[FastAPI, MagicMock]:
    app = FastAPI()
    group_service = MagicMock(spec_set=GroupService)
    group_service.check_key_uuid_for_route.return_value = key_bound
    budget_dao = MagicMock(spec_set=ProjectBudgetLimitDAO)
    budget_dao.get_by_project_uuid.return_value = []

    def factory() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transport)

    app.include_router(
        A2aRoute.get_a2a_router(
            A2aService(dao, http_client_factory=factory),
            A2aCatalogService(http_client_factory=factory),
            Admission(group_service, budget_dao),
        )
    )
    add_exception_handler(app, A2aError, a2a_exception_handler)
    add_exception_handler(app, ApiKeyError, api_key_exception_handler)
    gateway_config = GatewayConfig.model_validate(config or CONFIG)
    app.state.project_configs = {
        'proj': ProjectEntry(uuid=PROJECT_UUID, config=gateway_config)
    }
    app.state.routes = build_routes(gateway_config, project_uuid=str(PROJECT_UUID))
    app.state.token_validator = SimpleNamespace(
        validate_token=AsyncMock(side_effect=_validate_token)
    )
    if request_events:
        app.add_middleware(RequestEventMiddleware)
    else:
        app.add_middleware(_StampRequestUuid, value=str(uuid.uuid4()))
    return app, group_service


class Gateway:
    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        key_bound: bool = True,
        config: dict[str, Any] | None = None,
        request_events: bool = False,
    ) -> None:
        self.fake = FakeAgent()
        self.dao = InMemoryA2aTaskDAO()
        self.app, self.group_service = _make_app(
            transport or Router(self.fake),
            self.dao,
            key_bound=key_bound,
            config=config,
            request_events=request_events,
        )
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url='http://gw.test'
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
            f'{BASE}/agents/{agent}', json=_rpc(method, params, rid), headers=headers
        )

    async def create_task(self, agent: str = 'indexer') -> str:
        res = await self.rpc('SendMessage', _send_params(), agent=agent)
        task_id = res.json()['result']['task']['id']
        assert isinstance(task_id, str)
        return task_id

    async def tasks(self, headers: dict[str, str] = WORKFLOW) -> list[dict[str, Any]]:
        res = await self.client.get(f'{BASE}/tasks', headers=headers)
        assert res.status_code == 200
        return res.json()['tasks']


@pytest.fixture
async def gw() -> AsyncIterator[Gateway]:
    gateway = Gateway()
    async with gateway.client:
        yield gateway


def _rpc(method: str, params: dict[str, Any], rid: Any = 1) -> dict[str, Any]:
    return {'jsonrpc': '2.0', 'id': rid, 'method': method, 'params': params}


def _send_params(task_id: str | None = None) -> dict[str, Any]:
    message: dict[str, Any] = {
        'messageId': str(uuid.uuid4()),
        'role': 'ROLE_USER',
        'parts': [{'text': 'hi'}],
    }
    if task_id:
        message['taskId'] = task_id
    return {'message': message}


def _error(rid: Any, code: int, message: str) -> dict[str, Any]:
    return {'jsonrpc': '2.0', 'id': rid, 'error': {'code': code, 'message': message}}


# ---------------------------------------------------------------------------
# Catalog and cards
# ---------------------------------------------------------------------------


async def test_catalog_lists_the_routes_agents_with_cards_pointing_at_the_gateway(
    gw: Gateway,
):
    res = await gw.client.get(
        f'{BASE}/agents', params={'tag': 'index'}, headers=WORKFLOW
    )
    assert res.status_code == 200
    body = res.json()
    assert [a['name'] for a in body['agents']] == ['indexer']
    assert body['unreachable'] == ['ghost']  # a down agent is reported, not a 500
    entry = body['agents'][0]
    assert entry['card_url'] == (
        'http://gw.test/proj/agents/a2a/agents/indexer/.well-known/agent-card.json'
    )
    assert entry['card']['supportedInterfaces'] == [
        {
            'url': 'http://gw.test/proj/agents/a2a/agents/indexer',
            'protocolBinding': 'JSONRPC',
            'protocolVersion': '1.0',
        }
    ]

    res = await gw.client.get(
        f'{BASE}/agents', params={'skill': 'RENDER'}, headers=WORKFLOW
    )
    assert [a['name'] for a in res.json()['agents']] == ['pdf-generator']


async def test_card_is_public_and_rewritten(gw: Gateway):
    res = await gw.client.get(f'{BASE}/agents/indexer/.well-known/agent-card.json')
    assert res.status_code == 200
    card = res.json()
    assert card['supportedInterfaces'][0]['url'] == (
        'http://gw.test/proj/agents/a2a/agents/indexer'
    )
    assert list(card['securitySchemes']) == ['gateway']
    assert 'signatures' not in card


@pytest.mark.parametrize(
    'path',
    [
        '/proj/agents/a2a/agents/nope/.well-known/agent-card.json',
        # Configured, but on another route.
        '/proj/other/a2a/agents/indexer/.well-known/agent-card.json',
        '/proj/bare/a2a/agents/indexer/.well-known/agent-card.json',
        '/proj/nope/a2a/agents/indexer/.well-known/agent-card.json',
        '/nope/agents/a2a/agents/indexer/.well-known/agent-card.json',
    ],
)
async def test_card_of_an_agent_not_on_the_route_is_404(gw: Gateway, path: str):
    res = await gw.client.get(path)
    assert res.status_code == 404
    assert gw.fake.calls == []


async def test_card_of_an_unreachable_agent_is_502(gw: Gateway):
    res = await gw.client.get(f'{BASE}/agents/ghost/.well-known/agent-card.json')
    assert res.status_code == 502


# ---------------------------------------------------------------------------
# Admission
# ---------------------------------------------------------------------------


async def test_unauthenticated_is_refused(gw: Gateway):
    assert (await gw.client.get(f'{BASE}/agents')).status_code == 401
    bad_key = {'Authorization': 'Bearer nope'}
    assert (await gw.client.get(f'{BASE}/tasks', headers=bad_key)).status_code == 401

    res = await gw.client.post(
        f'{BASE}/agents/indexer', json=_rpc('GetTask', {'id': 'x'}, rid='abc')
    )
    assert res.status_code == 200
    assert res.json() == _error('abc', -32600, 'Missing API key')
    assert gw.fake.calls == []


async def test_a_key_not_bound_to_the_route_is_refused():
    gateway = Gateway(key_bound=False)
    async with gateway.client:
        res = await gateway.client.get(f'{BASE}/agents', headers=WORKFLOW)
        assert res.status_code == 403

        res = await gateway.rpc('SendMessage', _send_params(), rid=5)
        assert res.status_code == 200
        assert res.json() == _error(
            5, -32600, 'API Key not associated with route agents'
        )
    assert gateway.fake.calls == []
    gateway.group_service.check_key_uuid_for_route.assert_called_with(
        'proj/agents', uuid.UUID(KEYS['key-workflow'].api_key_uuid)
    )


@pytest.mark.parametrize(
    ('path', 'message'),
    [
        ('/proj/nope/a2a/agents/indexer', "Unknown project or route: 'proj/nope'"),
        ('/proj/agents/a2a/agents/nope', "Unknown agent 'nope' on 'proj/agents'"),
        ('/proj/bare/a2a/agents/indexer', "No A2A agents on 'proj/bare'"),
    ],
)
async def test_unknown_route_or_agent_is_a_jsonrpc_error(
    gw: Gateway, path: str, message: str
):
    res = await gw.client.post(
        path, json=_rpc('SendMessage', _send_params(), rid=2), headers=WORKFLOW
    )
    assert res.status_code == 200
    assert res.json() == _error(2, -32600, message)
    assert gw.fake.calls == []


# ---------------------------------------------------------------------------
# Proxy
# ---------------------------------------------------------------------------


async def test_send_message_records_the_task_under_the_key_that_created_it(
    gw: Gateway,
):
    task_id = await gw.create_task()

    _, _, upstream_headers = gw.fake.calls[-1]
    assert 'authorization' not in upstream_headers
    assert upstream_headers['a2a-version'] == '1.0'
    assert upstream_headers['x-rb-a2a-hops'] == '1'
    assert upstream_headers['x-agent-key'] == 'agent-secret'

    [task] = await gw.tasks()
    assert (task['id'], task['agent'], task['state'], task['hops']) == (
        task_id,
        'indexer',
        'TASK_STATE_WORKING',
        1,
    )
    assert task['context_id'] == gw.fake.tasks[task_id]['contextId']
    [row] = gw.dao.rows.values()
    assert row.owner_key_uuid == uuid.UUID(KEYS['key-workflow'].api_key_uuid)
    assert row.owner_group_uuid == uuid.UUID(KEYS['key-workflow'].group_uuid)
    assert await gw.tasks(OTHER) == []

    # A continuation goes through and updates the state.
    res = await gw.rpc('SendMessage', _send_params(task_id))
    assert res.json()['result']['task']['status']['state'] == 'TASK_STATE_COMPLETED'
    [task] = await gw.tasks()
    assert task['state'] == 'TASK_STATE_COMPLETED'


@pytest.mark.parametrize(
    ('method', 'params'),
    [
        ('GetTask', lambda t: {'id': t}),
        ('CancelTask', lambda t: {'id': t}),
        ('SendMessage', _send_params),
        ('GetTaskPushNotificationConfig', lambda t: {'taskId': t, 'id': 'cfg'}),
    ],
)
async def test_any_key_on_the_route_reaches_another_keys_task(
    gw: Gateway, method: str, params: Callable[[str], dict[str, Any]]
):
    """No ownership check: the call is forwarded and answered by the agent,
    and the task stays recorded under the key that created it.
    """
    task_id = await gw.create_task()
    calls_before = len(gw.fake.calls)

    res = await gw.rpc(method, params(task_id), OTHER, rid=7)

    assert res.json()['id'] == 7
    assert len(gw.fake.calls) == calls_before + 1
    assert gw.fake.calls[-1][1] == method
    [row] = gw.dao.rows.values()
    assert row.owner_key_uuid == uuid.UUID(KEYS['key-workflow'].api_key_uuid)


async def test_list_tasks_is_relayed_as_the_agent_answers_it(gw: Gateway):
    mine = await gw.create_task()
    other = (await gw.rpc('SendMessage', _send_params(), OTHER)).json()
    others = other['result']['task']['id']

    result = (await gw.rpc('ListTasks', {})).json()['result']

    assert [t['id'] for t in result['tasks']] == [mine, others]
    assert result['totalSize'] == 2
    # Listing records nothing: each task stays under the key that created it.
    owners = {row.task_id: row.owner_key_uuid for row in gw.dao.rows.values()}
    assert owners == {
        mine: uuid.UUID(KEYS['key-workflow'].api_key_uuid),
        others: uuid.UUID(KEYS['key-other'].api_key_uuid),
    }


async def test_hop_header_is_incremented_and_the_limit_enforced(gw: Gateway):
    await gw.rpc('SendMessage', _send_params(), {**WORKFLOW, 'X-RB-A2A-Hops': '2'})
    assert gw.fake.calls[-1][2]['x-rb-a2a-hops'] == '3'
    calls_before = len(gw.fake.calls)

    hops = {**WORKFLOW, 'X-RB-A2A-Hops': '3'}
    res = await gw.rpc('SendMessage', _send_params(), hops, rid=9)
    assert res.json() == _error(9, -32099, 'A2A hop limit exceeded (max_hops=3)')

    res = await gw.rpc(
        'SendMessage', _send_params(), {**WORKFLOW, 'X-RB-A2A-Hops': 'x'}
    )
    assert res.json()['error']['code'] == -32600

    # A negative count would let a client reset the chain and bypass the limit.
    res = await gw.rpc(
        'SendMessage', _send_params(), {**WORKFLOW, 'X-RB-A2A-Hops': '-100'}
    )
    assert res.json()['error']['code'] == -32600
    assert len(gw.fake.calls) == calls_before


async def test_the_routes_hop_limit_applies():
    config = json.loads(json.dumps(CONFIG))
    config['routes']['agents']['a2a_max_hops'] = 1
    gateway = Gateway(config=config)
    async with gateway.client:
        res = await gateway.rpc(
            'SendMessage', _send_params(), {**WORKFLOW, 'X-RB-A2A-Hops': '1'}
        )
    assert res.json()['error']['message'] == 'A2A hop limit exceeded (max_hops=1)'
    assert gateway.fake.calls == []


async def test_malformed_requests_are_jsonrpc_errors(gw: Gateway):
    res = await gw.client.post(
        f'{BASE}/agents/indexer',
        content=b'{not json',
        headers={**WORKFLOW, 'Content-Type': 'application/json'},
    )
    assert res.json() == _error(None, -32700, 'Parse error')
    res = await gw.client.post(
        f'{BASE}/agents/indexer', json={'jsonrpc': '2.0', 'id': 4}, headers=WORKFLOW
    )
    assert res.json() == _error(4, -32600, 'Invalid Request')
    assert gw.fake.calls == []


async def test_an_unreachable_agent_is_an_internal_error(gw: Gateway):
    res = await gw.rpc('SendMessage', _send_params(), rid=3, agent='ghost')
    assert res.status_code == 200
    assert res.json() == _error(3, -32603, "Upstream agent 'ghost' unreachable")


# ---------------------------------------------------------------------------
# Streaming
# ---------------------------------------------------------------------------


async def test_sse_is_relayed_in_order_and_the_state_tracked(gw: Gateway):
    async with gw.client.stream(
        'POST',
        f'{BASE}/agents/indexer',
        json=_rpc('SendStreamingMessage', _send_params()),
        headers=WORKFLOW,
    ) as res:
        assert res.headers['content-type'].startswith('text/event-stream')
        raw = b''.join([chunk async for chunk in res.aiter_bytes()])
    events = [json.loads(d)['result'] for d in SseDataParser().feed(raw)]
    assert [next(iter(e)) for e in events] == [
        'task',
        'statusUpdate',
        'artifactUpdate',
        'statusUpdate',
    ]
    task_id = events[0]['task']['id']

    tasks = await gw.tasks()
    assert [(t['id'], t['state']) for t in tasks] == [
        (task_id, 'TASK_STATE_INPUT_REQUIRED')
    ]


async def test_a_store_failure_does_not_cut_the_stream(gw: Gateway):
    gw.dao.fail_upserts = True
    async with gw.client.stream(
        'POST',
        f'{BASE}/agents/indexer',
        json=_rpc('SendStreamingMessage', _send_params()),
        headers=WORKFLOW,
    ) as res:
        raw = b''.join([chunk async for chunk in res.aiter_bytes()])
    assert len(SseDataParser().feed(raw)) == 4


class GatedStream(httpx.AsyncByteStream):
    """Yields one event, waits for the gate, then ends or breaks."""

    def __init__(self, gate: asyncio.Event, fail: bool) -> None:
        self.gate = gate
        self.fail = fail
        self.closed = False

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield _sse_frame(1, _status_update('t1', 'c1', 'TASK_STATE_WORKING'))
        await self.gate.wait()
        if self.fail:
            raise httpx.ReadError('upstream went away')
        yield _sse_frame(1, _status_update('t1', 'c1', 'TASK_STATE_COMPLETED'))

    @override
    async def aclose(self) -> None:
        self.closed = True


async def _call_asgi_streaming(
    app: FastAPI, on_chunk: Callable[[], None]
) -> list[bytes]:
    """Drive the app at the ASGI level: httpx's ASGITransport buffers responses."""
    body = json.dumps(_rpc('SendStreamingMessage', _send_params())).encode()
    path = f'{BASE}/agents/indexer'
    scope = {
        'type': 'http',
        'asgi': {'version': '3.0', 'spec_version': '2.4'},
        'http_version': '1.1',
        'method': 'POST',
        'scheme': 'http',
        'path': path,
        'raw_path': path.encode(),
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


@pytest.mark.parametrize('fail', [False, True])
async def test_sse_is_not_buffered_and_a_broken_upstream_ends_it_cleanly(fail: bool):
    gate = asyncio.Event()
    stream = GatedStream(gate, fail)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={'content-type': 'text/event-stream'}, stream=stream
        )

    gateway = Gateway(transport=httpx.MockTransport(handler))
    # The gate opens once the first event reached the client: this would time
    # out if the gateway buffered the stream.
    chunks = await _call_asgi_streaming(gateway.app, gate.set)

    assert b'TASK_STATE_WORKING' in chunks[0]
    tail = b''.join(chunks[1:])
    if fail:
        assert b'event: error' in tail
        assert b"Upstream agent 'indexer' stream interrupted" in tail
    else:
        assert b'TASK_STATE_COMPLETED' in tail
    assert stream.closed
    [row] = gateway.dao.rows.values()
    expected = 'TASK_STATE_WORKING' if fail else 'TASK_STATE_COMPLETED'
    assert (row.task_id, row.state) == ('t1', expected)


async def test_a_client_that_leaves_mid_stream_closes_the_upstream():
    gate = asyncio.Event()  # never opened: the upstream waits forever
    stream = GatedStream(gate, fail=False)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={'content-type': 'text/event-stream'}, stream=stream
        )

    gateway = Gateway(transport=httpx.MockTransport(handler))
    first_chunk = asyncio.Event()
    task = asyncio.create_task(_call_asgi_streaming(gateway.app, first_chunk.set))
    await asyncio.wait_for(first_chunk.wait(), timeout=5)
    task.cancel()  # the server cancels the request when its client leaves
    with pytest.raises(asyncio.CancelledError):
        await task
    assert stream.closed


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------

EVENTS_BUFFER = 'radicalbit_ai_gateway.events.events_processor._events_buffer'
EMIT_REQUEST = (
    'radicalbit_ai_gateway.middleware.request_event_middleware.emit_request_event'
)


@pytest.fixture
def recorded_events() -> Iterator[list[dict[str, Any]]]:
    """Collect the events these requests record, off the Celery buffer."""
    recorded: list[dict[str, Any]] = []
    with patch(EVENTS_BUFFER) as buffer:
        buffer.add.side_effect = recorded.append
        yield recorded


def _a2a_events(recorded: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in recorded if e['EVENT_TYPE'] is EventType.A2A_INVOCATION]


def _a2a(event: dict[str, Any]) -> dict[str, Any]:
    """Return the A2A columns of an event, by their short names."""
    return {k[4:].lower(): v for k, v in event.items() if k.startswith('A2A_')}


async def test_a_call_records_one_invocation_under_the_callers_identity(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    task_id = await gw.create_task()

    [event] = _a2a_events(recorded_events)
    assert _a2a(event) == {
        'method': 'SendMessage',
        'agent': 'indexer',
        'task_id': task_id,  # the agent's: the call named none
        'context_id': gw.fake.tasks[task_id]['contextId'],
        'state': 'TASK_STATE_WORKING',
        'hops': 1,
        'denied': '',
    }
    key = KEYS['key-workflow']
    assert event['API_KEY_UUID'] == key.api_key_uuid
    assert event['API_KEY_NAME'] == key.api_key_name
    assert event['GROUP_UUID'] == key.group_uuid
    assert event['ROUTE_NAME'] == 'agents'
    assert event['PROJECT_UUID'] == str(PROJECT_UUID)
    assert event['PROJECT_NAME'] == 'proj'
    assert event['VALUE'] == 1.0
    uuid.UUID(event['REQUEST_UUID'])

    await gw.rpc('SendMessage', _send_params(task_id))
    continued = _a2a(_a2a_events(recorded_events)[-1])
    assert (continued['task_id'], continued['state']) == (
        task_id,
        'TASK_STATE_COMPLETED',
    )


async def test_a_call_without_a_task_records_none(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    await gw.create_task()
    recorded_events.clear()

    await gw.rpc('ListTasks', {})

    [event] = _a2a_events(recorded_events)
    assert _a2a(event)['method'] == 'ListTasks'
    assert (_a2a(event)['task_id'], _a2a(event)['state']) == ('', '')


async def test_a_call_on_another_keys_task_is_recorded_under_the_caller(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    task_id = await gw.create_task()
    recorded_events.clear()

    await gw.rpc('GetTask', {'id': task_id}, OTHER)

    [event] = _a2a_events(recorded_events)
    assert event['API_KEY_UUID'] == KEYS['key-other'].api_key_uuid
    assert _a2a(event) == {
        'method': 'GetTask',
        'agent': 'indexer',
        'task_id': task_id,
        'context_id': gw.fake.tasks[task_id]['contextId'],
        'state': 'TASK_STATE_WORKING',
        'hops': 1,
        'denied': '',
    }


@pytest.mark.parametrize(
    ('call', 'denied', 'hops'),
    [
        pytest.param(
            {'headers': {**WORKFLOW, 'X-RB-A2A-Hops': '3'}}, 'hop_limit', 4, id='hops'
        ),
        pytest.param(
            {'headers': {**WORKFLOW, 'X-RB-A2A-Hops': 'x'}}, 'invalid', 0, id='header'
        ),
        pytest.param({'agent': 'ghost'}, 'upstream_unreachable', 1, id='unreachable'),
    ],
)
async def test_a_refused_call_records_why(
    gw: Gateway,
    recorded_events: list[dict[str, Any]],
    call: dict[str, Any],
    denied: str,
    hops: int,
):
    await gw.rpc('SendMessage', _send_params(), **call)

    [event] = _a2a_events(recorded_events)
    assert _a2a(event)['method'] == 'SendMessage'
    assert (_a2a(event)['denied'], _a2a(event)['hops']) == (denied, hops)


async def test_a_malformed_call_records_an_invalid_one(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    await gw.client.post(
        f'{BASE}/agents/indexer',
        content=b'{not json',
        headers={**WORKFLOW, 'Content-Type': 'application/json'},
    )

    [event] = _a2a_events(recorded_events)
    assert (_a2a(event)['method'], _a2a(event)['denied']) == ('', 'invalid')


async def test_a_key_not_bound_to_the_route_records_a_refusal(
    recorded_events: list[dict[str, Any]],
):
    gateway = Gateway(key_bound=False)
    async with gateway.client:
        await gateway.rpc('GetTask', {'id': 'some-task'})

    [event] = _a2a_events(recorded_events)
    assert event['API_KEY_UUID'] == KEYS['key-workflow'].api_key_uuid
    assert event['PROJECT_UUID'] == str(PROJECT_UUID)
    assert event['ROUTE_NAME'] == 'agents'
    assert _a2a(event) == {
        'method': 'GetTask',
        'agent': 'indexer',
        'task_id': 'some-task',
        'context_id': '',
        'state': '',
        'hops': 0,
        'denied': 'not_member',
    }


async def test_an_unknown_agent_records_a_refusal_without_its_alias(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    await gw.rpc('SendMessage', _send_params(), agent='made-up')

    [event] = _a2a_events(recorded_events)
    assert (_a2a(event)['agent'], _a2a(event)['denied']) == ('', 'invalid')


@pytest.mark.parametrize(
    ('path', 'headers'),
    [
        # No key: the event would credit no one.
        pytest.param(f'{BASE}/agents/indexer', {}, id='unauthenticated'),
        pytest.param(
            f'{BASE}/agents/indexer', {'Authorization': 'Bearer nope'}, id='bad-key'
        ),
        # A route the caller made up.
        pytest.param('/proj/nope/a2a/agents/indexer', WORKFLOW, id='unknown-route'),
    ],
)
async def test_a_refusal_with_no_known_caller_or_route_records_nothing(
    gw: Gateway,
    recorded_events: list[dict[str, Any]],
    path: str,
    headers: dict[str, str],
):
    res = await gw.client.post(
        path, json=_rpc('SendMessage', _send_params()), headers=headers
    )

    assert 'error' in res.json()
    assert _a2a_events(recorded_events) == []


async def test_a_stream_records_one_invocation_once_it_ends(
    recorded_events: list[dict[str, Any]],
):
    gate = asyncio.Event()
    stream = GatedStream(gate, fail=False)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={'content-type': 'text/event-stream'}, stream=stream
        )

    gateway = Gateway(transport=httpx.MockTransport(handler))
    recorded_mid_stream: list[int] = []

    def on_chunk() -> None:
        if not gate.is_set():
            recorded_mid_stream.append(len(_a2a_events(recorded_events)))
            gate.set()

    await _call_asgi_streaming(gateway.app, on_chunk)

    assert recorded_mid_stream == [0]
    [event] = _a2a_events(recorded_events)
    assert _a2a(event) == {
        'method': 'SendStreamingMessage',
        'agent': 'indexer',
        'task_id': 't1',
        'context_id': 'c1',
        'state': 'TASK_STATE_COMPLETED',  # the last state the stream reported
        'hops': 1,
        'denied': '',
    }


async def test_a_stream_the_client_leaves_is_still_recorded(
    recorded_events: list[dict[str, Any]],
):
    stream = GatedStream(asyncio.Event(), fail=False)  # never ends

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={'content-type': 'text/event-stream'}, stream=stream
        )

    gateway = Gateway(transport=httpx.MockTransport(handler))
    first_chunk = asyncio.Event()
    task = asyncio.create_task(_call_asgi_streaming(gateway.app, first_chunk.set))
    await asyncio.wait_for(first_chunk.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    [event] = _a2a_events(recorded_events)
    assert _a2a(event)['state'] == 'TASK_STATE_WORKING'


# ---------------------------------------------------------------------------
# Task journey: A2A_TASK_STATUS
# ---------------------------------------------------------------------------

SUBMITTED = 'TASK_STATE_SUBMITTED'
WORKING = 'TASK_STATE_WORKING'
INPUT_REQUIRED = 'TASK_STATE_INPUT_REQUIRED'
COMPLETED = 'TASK_STATE_COMPLETED'


def _status_events(recorded: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in recorded if e['EVENT_TYPE'] is EventType.A2A_TASK_STATUS]


def _journey(recorded: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """Return the task, state and method of each state change recorded."""
    return [
        (e['A2A_TASK_ID'], e['A2A_STATE'], e['A2A_METHOD'])
        for e in _status_events(recorded)
    ]


def _task_result(state: str) -> dict[str, Any]:
    return {'task': {'id': 't1', 'contextId': 'c1', 'status': {'state': state}}}


def _sse_agent(*results: dict[str, Any]) -> httpx.MockTransport:
    """Return an agent that streams ``results``, one SSE event each."""
    wire = b''.join(_sse_frame(1, result) for result in results)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={'content-type': 'text/event-stream'}, content=wire
        )

    return httpx.MockTransport(handler)


async def _waiting_task(gateway: Gateway) -> None:
    """Store task t1 as the gateway last saw it: waiting for input."""
    key = KEYS['key-workflow']
    await gateway.dao.upsert(
        PROJECT_UUID,
        'agents',
        'indexer',
        A2aTaskUpdate('t1', 'c1', INPUT_REQUIRED),
        A2aTaskOwner(uuid.UUID(key.api_key_uuid), uuid.UUID(key.group_uuid)),
        1,
    )


async def test_a_stream_records_each_state_change_of_the_task(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    async with gw.client.stream(
        'POST',
        f'{BASE}/agents/indexer',
        json=_rpc('SendStreamingMessage', _send_params()),
        headers=WORKFLOW,
    ) as res:
        await res.aread()
    [task_id] = gw.fake.tasks

    method = 'SendStreamingMessage'
    assert _journey(recorded_events) == [
        (task_id, SUBMITTED, method),  # first seen: no state stored before
        (task_id, WORKING, method),
        (task_id, INPUT_REQUIRED, method),  # the artifact update has no state
    ]
    events = _status_events(recorded_events)
    times = [e['TIMESTAMP'] for e in events]
    assert times == sorted(times)
    assert {e['A2A_CONTEXT_ID'] for e in events} == {
        gw.fake.tasks[task_id]['contextId']
    }
    assert {(e['A2A_AGENT'], e['A2A_HOPS']) for e in events} == {('indexer', 1)}
    assert {e['API_KEY_UUID'] for e in events} == {KEYS['key-workflow'].api_key_uuid}


async def test_a_streamed_state_change_is_recorded_as_it_arrives(
    recorded_events: list[dict[str, Any]],
):
    recorded_mid_stream: list[list[tuple[str, str, str]]] = []

    class Probe(httpx.AsyncByteStream):
        """Looks at the recorded events before sending its second event."""

        @override
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield _sse_frame(1, _status_update('t1', 'c1', WORKING))
            recorded_mid_stream.append(_journey(recorded_events))
            yield _sse_frame(1, _status_update('t1', 'c1', COMPLETED))

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={'content-type': 'text/event-stream'}, stream=Probe()
        )

    gateway = Gateway(transport=httpx.MockTransport(handler))
    async with gateway.client:
        await gateway.rpc('SendStreamingMessage', _send_params())

    method = 'SendStreamingMessage'
    assert recorded_mid_stream == [[('t1', WORKING, method)]]
    assert _journey(recorded_events) == [
        ('t1', WORKING, method),
        ('t1', COMPLETED, method),
    ]


async def test_a_state_a_stream_repeats_is_recorded_once(
    recorded_events: list[dict[str, Any]],
):
    gateway = Gateway(
        transport=_sse_agent(
            _task_result(WORKING),
            _status_update('t1', 'c1', WORKING),
            {'artifactUpdate': {'taskId': 't1', 'contextId': 'c1', 'artifact': {}}},
            _status_update('t1', 'c1', WORKING),
            _status_update('t1', 'c1', COMPLETED),
            _task_result(COMPLETED),
        )
    )
    async with gateway.client:
        await gateway.rpc('SendStreamingMessage', _send_params())

    method = 'SendStreamingMessage'
    assert _journey(recorded_events) == [
        ('t1', WORKING, method),
        ('t1', COMPLETED, method),
    ]


async def test_answers_record_a_change_from_the_stored_state_only(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    task_id = await gw.create_task()
    await gw.rpc('GetTask', {'id': task_id})  # still WORKING: nothing new
    await gw.rpc('SendMessage', _send_params(task_id))
    await gw.rpc('GetTask', {'id': task_id}, OTHER)  # still COMPLETED

    assert _journey(recorded_events) == [
        (task_id, WORKING, 'SendMessage'),
        (task_id, COMPLETED, 'SendMessage'),
    ]


async def test_the_callers_answer_ends_the_wait_when_it_reaches_the_gateway(
    recorded_events: list[dict[str, Any]],
):
    agent_called_at: list[datetime] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        agent_called_at.append(datetime.now(tz=UTC))
        await asyncio.sleep(0.05)  # the agent works on the answer
        body = {'jsonrpc': '2.0', 'id': 1, 'result': _task_result(COMPLETED)}
        return httpx.Response(200, json=body)

    gateway = Gateway(transport=httpx.MockTransport(handler))
    await _waiting_task(gateway)
    async with gateway.client:
        sent_at = datetime.now(tz=UTC)
        await gateway.rpc('SendMessage', _send_params('t1'))

    # The agent reported no WORKING: the task worked from the answer's arrival.
    assert _journey(recorded_events) == [
        ('t1', WORKING, 'SendMessage'),
        ('t1', COMPLETED, 'SendMessage'),
    ]
    working, completed = _status_events(recorded_events)
    assert sent_at <= working['TIMESTAMP'] <= agent_called_at[0]
    assert completed['TIMESTAMP'] - working['TIMESTAMP'] >= timedelta(seconds=0.05)


async def test_a_resumed_stream_echoing_the_wait_records_working_once(
    recorded_events: list[dict[str, Any]],
):
    gateway = Gateway(
        transport=_sse_agent(
            _task_result(INPUT_REQUIRED),  # the task as it was: no new wait
            _status_update('t1', 'c1', WORKING),
            _status_update('t1', 'c1', COMPLETED),
        )
    )
    await _waiting_task(gateway)
    async with gateway.client:
        sent_at = datetime.now(tz=UTC)
        await gateway.rpc('SendStreamingMessage', _send_params('t1'))

    method = 'SendStreamingMessage'
    assert _journey(recorded_events) == [
        ('t1', WORKING, method),
        ('t1', COMPLETED, method),
    ]
    working, _ = _status_events(recorded_events)
    assert working['TIMESTAMP'] >= sent_at


@pytest.mark.parametrize(
    ('method', 'params'),
    [
        # The agent asks again: the wait goes on.
        pytest.param('SendMessage', _send_params('t1'), id='asked-again'),
        # A poll of a task still waiting.
        pytest.param('GetTask', {'id': 't1'}, id='polled'),
    ],
)
async def test_a_task_still_waiting_records_nothing(
    recorded_events: list[dict[str, Any]], method: str, params: dict[str, Any]
):
    def handler(request: httpx.Request) -> httpx.Response:
        result = _task_result(INPUT_REQUIRED)
        if method == 'GetTask':
            result = result['task']
        return httpx.Response(200, json={'jsonrpc': '2.0', 'id': 1, 'result': result})

    gateway = Gateway(transport=httpx.MockTransport(handler))
    await _waiting_task(gateway)
    async with gateway.client:
        await gateway.rpc(method, params)

    assert _status_events(recorded_events) == []


async def test_a_poll_that_finds_the_wait_over_records_it_when_observed(
    recorded_events: list[dict[str, Any]],
):
    def handler(request: httpx.Request) -> httpx.Response:
        result = _task_result(WORKING)['task']
        return httpx.Response(200, json={'jsonrpc': '2.0', 'id': 1, 'result': result})

    gateway = Gateway(transport=httpx.MockTransport(handler))
    await _waiting_task(gateway)
    async with gateway.client:
        await gateway.rpc('GetTask', {'id': 't1'})

    assert _journey(recorded_events) == [('t1', WORKING, 'GetTask')]


@pytest.mark.parametrize(
    ('call', 'key_bound'),
    [
        pytest.param({'headers': {**WORKFLOW, 'X-RB-A2A-Hops': '3'}}, True, id='hops'),
        pytest.param({'agent': 'ghost'}, True, id='unreachable'),
        pytest.param({'agent': 'made-up'}, True, id='unknown-agent'),
        pytest.param({}, False, id='not-member'),
    ],
)
async def test_a_refused_call_records_no_task_status(
    recorded_events: list[dict[str, Any]], call: dict[str, Any], key_bound: bool
):
    gateway = Gateway(key_bound=key_bound)
    await _waiting_task(gateway)
    async with gateway.client:
        res = await gateway.rpc('SendMessage', _send_params('t1'), **call)

    assert 'error' in res.json()
    assert gateway.fake.calls == []
    assert _status_events(recorded_events) == []


async def test_an_agents_error_records_no_task_status(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    res = await gw.rpc('GetTask', {'id': 'unknown'})

    assert res.json()['error']['code'] == -32001
    assert _status_events(recorded_events) == []


async def _request_event(
    method: str,
    params: dict[str, Any],
    *,
    gateway: Gateway | None = None,
    **rpc: Any,
) -> RequestEventPayload:
    """Send one call through RequestEventMiddleware; return its REQUEST event."""
    gateway = gateway or Gateway(request_events=True)
    async with gateway.client:
        with patch(EMIT_REQUEST) as emit:
            res = await gateway.rpc(method, params, **rpc)
    assert res.status_code == 200
    payload = emit.call_args.args[0]
    assert isinstance(payload, RequestEventPayload)
    assert payload.request_type is RequestType.A2A
    return payload


async def test_a_forwarded_call_is_a_successful_request(
    recorded_events: list[dict[str, Any]],
):
    payload = await _request_event('SendMessage', _send_params())

    assert payload.status is RequestStatus.SUCCESS
    assert payload.http_status_code == 200
    assert payload.api_key_uuid == KEYS['key-workflow'].api_key_uuid
    assert payload.route_name == 'agents'
    assert payload.is_streaming is False
    [event] = _a2a_events(recorded_events)
    assert event['REQUEST_UUID'] == payload.request_uuid


@pytest.mark.parametrize(
    ('method', 'params', 'rpc', 'error_code'),
    [
        # Refused by the gateway.
        pytest.param(
            'GetTask',
            {'id': 't1'},
            {'headers': {**WORKFLOW, 'X-RB-A2A-Hops': '3'}},
            str(-32099),
            id='hop-limit',
        ),
        pytest.param(
            'SendMessage', _send_params(), {'agent': 'ghost'}, str(-32603), id='down'
        ),
        pytest.param(
            'SendMessage',
            _send_params(),
            {'headers': {'A2A-Version': '1.0'}},
            str(-32600),
            id='unauthenticated',
        ),
        # Forwarded, and answered with an error by the agent.
        pytest.param('NoSuchMethod', {}, {}, str(-32601), id='agent-error'),
    ],
)
async def test_a_jsonrpc_error_over_200_is_a_handled_error_request(
    recorded_events: list[dict[str, Any]],
    method: str,
    params: dict[str, Any],
    rpc: dict[str, Any],
    error_code: str,
):
    """As MCP's: the status code says success, the JSON-RPC error does not."""
    payload = await _request_event(method, params, **rpc)

    assert payload.http_status_code == 200
    assert payload.status is RequestStatus.HANDLED_ERROR
    assert payload.error_type == 'a2a_jsonrpc_error'
    assert payload.error_code == error_code


async def test_a_relayed_stream_is_a_streaming_request(
    recorded_events: list[dict[str, Any]],
):
    payload = await _request_event('SendStreamingMessage', _send_params())

    assert payload.is_streaming is True
    assert payload.status is RequestStatus.SUCCESS
    [event] = _a2a_events(recorded_events)
    assert _a2a(event)['state'] == 'TASK_STATE_INPUT_REQUIRED'


# ---------------------------------------------------------------------------
# Traces
# ---------------------------------------------------------------------------

ROOT_SPAN = 'a2a_request.workflow'
AGENT_SPAN = 'a2a_upstream_request.task'
A2A_ATTR = 'traceloop.association.properties.rb.gateway.'


async def _spans_of(
    span_collector: Any, send: Callable[[], Any]
) -> dict[str, ReadableSpan]:
    """Return the gateway's spans one call leaves, by name; ``send`` makes the
    call. The fake agent's FastAPI spans are left out.
    """
    span_collector.spans.clear()
    span_collector.on = True
    try:
        res = await send()
    finally:
        span_collector.on = False
    assert res.status_code == 200
    gateway_spans: list[ReadableSpan] = [
        span
        for span in span_collector.spans
        if span.name.endswith(('.workflow', '.task'))
    ]
    spans = {span.name: span for span in gateway_spans}
    assert len(spans) == len(gateway_spans)
    return spans


def _attr(span: ReadableSpan, name: str) -> object:
    return (span.attributes or {}).get(f'{A2A_ATTR}{name}')


def _io(span: ReadableSpan, name: str) -> Any:
    raw = (span.attributes or {})[f'traceloop.entity.{name}']
    assert isinstance(raw, str)
    return json.loads(raw)


def _is_child(span: ReadableSpan, parent: ReadableSpan) -> bool:
    return span.parent is not None and span.parent.span_id == parent.context.span_id


def _lasts(span: ReadableSpan) -> int:
    assert span.start_time is not None
    assert span.end_time is not None
    return span.end_time - span.start_time


async def test_the_agent_call_is_a_span_with_the_request_and_the_answer(
    gw: Gateway, span_collector: Any
):
    params = _send_params()
    spans = await _spans_of(span_collector, lambda: gw.rpc('SendMessage', params))

    root, agent = spans[ROOT_SPAN], spans[AGENT_SPAN]
    assert _is_child(agent, root)
    assert agent.status.status_code is not StatusCode.ERROR
    assert _attr(agent, 'operation_category') == 'invocation'
    assert _attr(agent, 'a2a_upstream_status') == '200'
    # The JSON-RPC request in, the agent's answer out.
    assert _io(agent, 'input')['args'][1] == _rpc('SendMessage', params)
    task = _io(agent, 'output')['result']['task']
    assert _attr(agent, 'a2a_task_id') == task['id']
    # The agent's static headers never reach the trace.
    assert 'agent-secret' not in json.dumps(dict(agent.attributes or {}))
    # The request's span says how the call ended.
    assert _attr(root, 'operation_category') == 'endpoint'
    assert _attr(root, 'a2a_task_id') == task['id']
    assert _attr(root, 'a2a_state') == 'TASK_STATE_WORKING'
    assert root.status.status_code is not StatusCode.ERROR


class SlowStream(httpx.AsyncByteStream):
    """Two events, a pause between them."""

    PAUSE = 0.05

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield _sse_frame(1, _status_update('t1', 'c1', 'TASK_STATE_WORKING'))
        await asyncio.sleep(self.PAUSE)
        yield _sse_frame(1, _status_update('t1', 'c1', 'TASK_STATE_COMPLETED'))


def _streaming_gateway(stream: httpx.AsyncByteStream) -> Gateway:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={'content-type': 'text/event-stream'}, stream=stream
        )

    return Gateway(transport=httpx.MockTransport(handler))


async def test_a_streamed_call_is_traced_until_the_stream_ends(span_collector: Any):
    gateway = _streaming_gateway(SlowStream())
    async with gateway.client:
        spans = await _spans_of(
            span_collector,
            lambda: gateway.rpc('SendStreamingMessage', _send_params()),
        )

    root, agent = spans[ROOT_SPAN], spans[AGENT_SPAN]
    assert _is_child(agent, root)
    pause = int(SlowStream.PAUSE * 1e9)
    assert _lasts(agent) >= pause
    assert root.end_time is not None
    assert agent.end_time is not None
    assert root.end_time >= agent.end_time
    # The last event's state, on the agent call's span and the request's.
    for span in (agent, root):
        assert _attr(span, 'a2a_task_id') == 't1'
        assert _attr(span, 'a2a_state') == 'TASK_STATE_COMPLETED'
        assert span.status.status_code is not StatusCode.ERROR


async def test_a_broken_stream_fails_both_spans(span_collector: Any):
    gate = asyncio.Event()
    gate.set()
    gateway = _streaming_gateway(GatedStream(gate, fail=True))
    async with gateway.client:
        spans = await _spans_of(
            span_collector,
            lambda: gateway.rpc('SendStreamingMessage', _send_params()),
        )

    root, agent = spans[ROOT_SPAN], spans[AGENT_SPAN]
    assert agent.status.status_code is StatusCode.ERROR
    assert root.status.status_code is StatusCode.ERROR
    assert root.status.description == "Upstream agent 'indexer' stream interrupted"
    assert _attr(root, 'a2a_error_code') == '-32603'


async def test_an_agents_jsonrpc_error_fails_both_spans(
    gw: Gateway, span_collector: Any
):
    spans = await _spans_of(span_collector, lambda: gw.rpc('NoSuchMethod', {}))

    for span in (spans[AGENT_SPAN], spans[ROOT_SPAN]):
        assert span.status.status_code is StatusCode.ERROR
        assert span.status.description == 'Method not found'
        assert _attr(span, 'a2a_error_code') == '-32601'


async def test_an_unreachable_agent_fails_the_agent_call_span(
    gw: Gateway, span_collector: Any
):
    spans = await _spans_of(
        span_collector, lambda: gw.rpc('SendMessage', _send_params(), agent='ghost')
    )

    agent, root = spans[AGENT_SPAN], spans[ROOT_SPAN]
    assert agent.status.status_code is StatusCode.ERROR
    assert [event.name for event in agent.events] == ['exception']
    assert root.status.status_code is StatusCode.ERROR
    assert root.status.description == "Upstream agent 'ghost' unreachable"
    assert _attr(root, 'a2a_denied') == 'upstream_unreachable'


async def test_a_refused_call_never_calls_the_agent(gw: Gateway, span_collector: Any):
    headers = {**WORKFLOW, 'X-RB-A2A-Hops': '3'}
    spans = await _spans_of(
        span_collector, lambda: gw.rpc('GetTask', {'id': 't1'}, headers=headers)
    )

    assert AGENT_SPAN not in spans
    root = spans[ROOT_SPAN]
    assert root.status.status_code is StatusCode.ERROR
    assert _attr(root, 'a2a_denied') == 'hop_limit'
    assert _attr(root, 'a2a_error_code') == '-32099'
