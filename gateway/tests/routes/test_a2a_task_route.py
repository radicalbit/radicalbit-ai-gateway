from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

from fastapi import FastAPI
from fastapi_pagination import Page, Params
from httpx import ASGITransport, AsyncClient
import pytest

from radicalbit_ai_gateway.middleware.exception_handlers import add_exception_handler
from radicalbit_ai_gateway.models.a2a_task_dto import (
    A2aAgentDTO,
    A2aRefusedCallDTO,
    A2aRouteAgentsDTO,
    A2aTaskDetailDTO,
    A2aTaskDTO,
    A2aTaskJourneyDTO,
    A2aTaskLlmCallDTO,
    A2aTaskLlmUsageDTO,
    A2aTaskStateDTO,
)
from radicalbit_ai_gateway.routes.a2a_task_route import A2aTaskRoute
from radicalbit_ai_gateway.services.a2a_task_service import A2aTaskService
from radicalbit_ai_gateway.services.project_service import ProjectService
from radicalbit_ai_gateway.utils.exceptions import (
    AuthRegistryError,
    GatewayError,
    GatewayNotFoundError,
    ProjectNotFoundError,
    auth_registry_exception_handler,
    gateway_exception_handler,
)

PROJECT_UUID = UUID('22222222-2222-2222-2222-222222222222')
PROJECT_NAME = 'test-project'
PROJECT_BASE = f'/public/api/v1/projects/{PROJECT_UUID}'
BASE_URL = 'http://gw.test'
KEY_UUID = UUID('660e8400-e29b-41d4-a716-446655440003')
GROUP_UUID = UUID('550e8400-e29b-41d4-a716-446655440003')
REQUEST_UUID = UUID('33333333-3333-3333-3333-333333333333')
AT = datetime(2025, 1, 8, 10, 0, 0, tzinfo=timezone.utc)
AT_EPOCH = 1736330400

TASK = A2aTaskDTO(
    route_name='agents',
    agent_id='indexer',
    task_id='t1',
    context_id='c1',
    state='TASK_STATE_WORKING',
    owner_key_uuid=KEY_UUID,
    owner_key_name='alice',
    owner_group_uuid=GROUP_UUID,
    owner_group_name=None,
    hops=0,
    created_at=AT_EPOCH,
    updated_at=AT_EPOCH + 30,
)
REFUSED = A2aRefusedCallDTO(
    timestamp=AT_EPOCH,
    request_uuid=REQUEST_UUID,
    route_name='agents',
    agent_id='indexer',
    method='SendMessage',
    hops=5,
    denied='hop_limit',
    key_uuid=KEY_UUID,
    key_name='alice',
    group_uuid=GROUP_UUID,
    group_name='team',
)
DETAIL = A2aTaskDetailDTO(
    task=TASK,
    events=[],
    journey=A2aTaskJourneyDTO(
        states=[
            A2aTaskStateDTO(
                state='TASK_STATE_COMPLETED',
                entered_at=AT,
                duration_ms=None,
                request_uuid=REQUEST_UUID,
                observed_after_ms=880,
            )
        ],
        input_wait_ms=0,
        input_wait_ongoing=False,
    ),
    llm=A2aTaskLlmUsageDTO(
        calls=1,
        input_tokens=10,
        output_tokens=2,
        cost=0.000171,
        items=[
            A2aTaskLlmCallDTO(
                timestamp=AT_EPOCH,
                request_uuid=REQUEST_UUID,
                model='gpt-4o',
                input_tokens=10,
                output_tokens=2,
                cost=0.000171,
            )
        ],
    ),
)


@pytest.fixture
def services():
    service = MagicMock(spec_set=A2aTaskService)
    project = MagicMock(spec_set=ProjectService)
    project_out = MagicMock()
    project_out.name = PROJECT_NAME
    project.get_by_uuid = AsyncMock(return_value=project_out)
    project.validate_exists = AsyncMock(return_value=None)
    return SimpleNamespace(a2a=service, project=project)


@pytest.fixture
def app(services):
    app = FastAPI()
    add_exception_handler(app, GatewayError, gateway_exception_handler)
    add_exception_handler(app, AuthRegistryError, auth_registry_exception_handler)
    app.include_router(
        A2aTaskRoute.get_a2a_task_router(
            a2a_task_service=services.a2a, project_service=services.project
        ),
        prefix='/public/api/v1',
    )
    app.state.project_configs = {PROJECT_NAME: MagicMock()}
    return app


async def _get(app, path, params=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL
    ) as client:
        return await client.get(f'{PROJECT_BASE}{path}', params=params)


async def test_agents_returns_the_catalog_of_the_served_config(app, services):
    services.a2a.get_agents = AsyncMock(
        return_value=[
            A2aRouteAgentsDTO(
                route_name='agents',
                agents=[
                    A2aAgentDTO(
                        agent_id='ghost', url='http://g', reachable=False, card=None
                    )
                ],
            )
        ]
    )

    res = await _get(app, '/a2a/agents')

    assert res.status_code == 200
    assert res.json() == [
        {
            'routeName': 'agents',
            'agents': [
                {
                    'agentId': 'ghost',
                    'url': 'http://g',
                    'reachable': False,
                    'card': None,
                }
            ],
        }
    ]
    config = app.state.project_configs[PROJECT_NAME].config
    services.a2a.get_agents.assert_awaited_once_with(
        base_url=f'{BASE_URL}/', project_name=PROJECT_NAME, config=config
    )


async def test_agents_without_a_served_config_is_empty(app, services):
    app.state.project_configs = {}
    services.a2a.get_agents = AsyncMock()

    res = await _get(app, '/a2a/agents')

    assert (res.status_code, res.json()) == (200, [])
    services.a2a.get_agents.assert_not_awaited()


async def test_tasks_are_served_in_a_page(app, services):
    services.a2a.get_tasks = AsyncMock(
        return_value=Page[A2aTaskDTO].create([TASK], Params(page=2, size=1), total=3)
    )

    res = await _get(app, '/a2a/tasks', {'_page': 2, '_limit': 1})

    assert res.status_code == 200
    body = res.json()
    assert (body['total'], body['page'], body['size'], body['pages']) == (3, 2, 1, 3)
    assert body['items'] == [
        {
            'routeName': 'agents',
            'agentId': 'indexer',
            'taskId': 't1',
            'contextId': 'c1',
            'state': 'TASK_STATE_WORKING',
            'ownerKeyUuid': str(KEY_UUID),
            'ownerKeyName': 'alice',
            'ownerGroupUuid': str(GROUP_UUID),
            'ownerGroupName': None,
            'hops': 0,
            'createdAt': AT_EPOCH,
            'updatedAt': AT_EPOCH + 30,
        }
    ]


async def test_tasks_forward_every_filter(app, services):
    services.a2a.get_tasks = AsyncMock(
        return_value=Page[A2aTaskDTO].create([], Params(page=2, size=1), total=0)
    )

    await _get(
        app,
        '/a2a/tasks',
        {
            'routes': ['agents', 'other'],
            'agent': 'indexer',
            'state': 'TASK_STATE_WORKING',
            '_page': 2,
            '_limit': 1,
        },
    )

    services.a2a.get_tasks.assert_awaited_once_with(
        project_uuid=PROJECT_UUID,
        route_names=['agents', 'other'],
        agent_id='indexer',
        state='TASK_STATE_WORKING',
        params=Params(page=2, size=1),
    )


async def test_tasks_reject_a_limit_above_100(app, services):
    res = await _get(app, '/a2a/tasks', {'_limit': 101})

    assert res.status_code == 422


async def test_refused_calls_are_served_in_a_page(app, services):
    services.a2a.get_refused_calls = AsyncMock(
        return_value=Page[A2aRefusedCallDTO].create(
            [REFUSED], Params(page=2, size=1), total=3
        )
    )

    res = await _get(app, '/a2a/refused-calls', {'_page': 2, '_limit': 1})

    assert res.status_code == 200
    body = res.json()
    assert (body['total'], body['page'], body['size'], body['pages']) == (3, 2, 1, 3)
    assert body['items'] == [
        {
            'timestamp': AT_EPOCH,
            'requestUuid': str(REQUEST_UUID),
            'routeName': 'agents',
            'agentId': 'indexer',
            'method': 'SendMessage',
            'hops': 5,
            'denied': 'hop_limit',
            'keyUuid': str(KEY_UUID),
            'keyName': 'alice',
            'groupUuid': str(GROUP_UUID),
            'groupName': 'team',
        }
    ]


async def test_refused_calls_forward_every_filter(app, services):
    services.a2a.get_refused_calls = AsyncMock(
        return_value=Page[A2aRefusedCallDTO].create([], Params(page=2, size=1), total=0)
    )

    await _get(
        app,
        '/a2a/refused-calls',
        {
            'routes': ['agents', 'other'],
            'agent': 'indexer',
            '_from': 1736208000,
            '_to': 1736380800,
            'tags': 'env=prod',
            '_page': 2,
            '_limit': 1,
        },
    )

    services.a2a.get_refused_calls.assert_awaited_once_with(
        project_uuid=PROJECT_UUID,
        route_names=['agents', 'other'],
        agent_id='indexer',
        _from=datetime.fromtimestamp(1736208000, timezone.utc),
        _to=datetime.fromtimestamp(1736380800, timezone.utc),
        params=Params(page=2, size=1),
        tags=['env=prod'],
    )


async def test_refused_calls_reject_a_limit_above_100(app, services):
    res = await _get(app, '/a2a/refused-calls', {'_limit': 101})

    assert res.status_code == 422


async def test_refused_calls_reject_a_malformed_tag(app, services):
    res = await _get(app, '/a2a/refused-calls', {'tags': 'not-a-tag'})

    assert res.status_code == 400


async def test_task_detail_is_served(app, services):
    services.a2a.get_task_detail = AsyncMock(return_value=DETAIL)

    res = await _get(app, '/a2a/tasks/agents/indexer/t1')

    assert res.status_code == 200
    assert res.json()['journey']['states'] == [
        {
            'state': 'TASK_STATE_COMPLETED',
            'enteredAt': '2025-01-08T10:00:00Z',
            'durationMs': None,
            'requestUuid': str(REQUEST_UUID),
            'observedAfterMs': 880,
        }
    ]
    assert res.json()['llm']['items'] == [
        {
            'timestamp': AT_EPOCH,
            'requestUuid': str(REQUEST_UUID),
            'model': 'gpt-4o',
            'inputTokens': 10,
            'outputTokens': 2,
            'cost': 0.000171,
        }
    ]
    services.a2a.get_task_detail.assert_awaited_once_with(
        project_uuid=PROJECT_UUID,
        route_name='agents',
        agent_id='indexer',
        task_id='t1',
    )


async def test_an_unknown_task_is_404(app, services):
    services.a2a.get_task_detail = AsyncMock(side_effect=GatewayNotFoundError('no'))

    res = await _get(app, '/a2a/tasks/agents/indexer/nope')

    assert res.status_code == 404


@pytest.mark.parametrize(
    'path',
    ['/a2a/tasks', '/a2a/tasks/agents/indexer/t1', '/a2a/refused-calls'],
)
async def test_an_unknown_project_is_404(app, services, path):
    services.project.validate_exists = AsyncMock(
        side_effect=ProjectNotFoundError('missing')
    )

    assert (await _get(app, path)).status_code == 404
