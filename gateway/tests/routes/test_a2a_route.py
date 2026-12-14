import asyncio
from datetime import datetime, timezone
import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

import anyio
from fastapi import FastAPI
from fastapi_pagination import Page, Params
from httpx import ASGITransport, AsyncClient
import pytest

from radicalbit_ai_gateway.middleware.exception_handlers import add_exception_handler
from radicalbit_ai_gateway.models.a2a_admin_dto import (
    A2aAgentDTO,
    A2aKeyUsageDTO,
    A2aRefusedCallDTO,
    A2aRouteAgentsDTO,
    A2aTaskDetailDTO,
    A2aTaskDTO,
    A2aTaskJourneyDTO,
    A2aTaskLlmUsageDTO,
)
from radicalbit_ai_gateway.models.mcp_usage_dto import (
    McpServerChartDataDTO,
    McpServerChartDataSeriesDTO,
)
from radicalbit_ai_gateway.routes.a2a_route import A2aAdminRoute
from radicalbit_ai_gateway.services.a2a_admin_service import A2aAdminService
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
ROUTE_ASYNCIO = 'radicalbit_ai_gateway.routes.a2a_route.asyncio'

TASK = A2aTaskDTO(
    route_name='agents',
    agent_alias='indexer',
    task_id='t1',
    context_id='c1',
    state='TASK_STATE_WORKING',
    owner_key_uuid=KEY_UUID,
    owner_key_name='alice',
    owner_group_uuid=GROUP_UUID,
    owner_group_name=None,
    hops=0,
    created_at=1736330400,
    updated_at=1736330430,
)
CHART = McpServerChartDataDTO(
    granularity='hours',
    timestamp=[1736330400],
    data=[McpServerChartDataSeriesDTO(name='indexer', data=[2])],
    total=2,
)


@pytest.fixture
def services():
    service = MagicMock(spec_set=A2aAdminService)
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
        A2aAdminRoute.get_a2a_admin_router(services.a2a, services.project),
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
                        alias='ghost', url='http://g', reachable=False, card=None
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
                {'alias': 'ghost', 'url': 'http://g', 'reachable': False, 'card': None}
            ],
        }
    ]
    config = app.state.project_configs[PROJECT_NAME].config
    services.a2a.get_agents.assert_awaited_once_with(
        f'{BASE_URL}/', PROJECT_NAME, config
    )


async def test_agents_without_a_served_config_is_empty(app, services):
    app.state.project_configs = {}
    services.a2a.get_agents = AsyncMock()

    res = await _get(app, '/a2a/agents')

    assert (res.status_code, res.json()) == (200, [])
    services.a2a.get_agents.assert_not_awaited()


async def test_tasks_forwards_filters_and_paging(app, services):
    services.a2a.get_tasks = AsyncMock(
        return_value=Page[A2aTaskDTO].create([TASK], Params(page=2, size=1), total=3)
    )

    res = await _get(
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

    assert res.status_code == 200
    body = res.json()
    assert (body['total'], body['page'], body['size'], body['pages']) == (3, 2, 1, 3)
    assert body['items'] == [
        {
            'routeName': 'agents',
            'agentAlias': 'indexer',
            'taskId': 't1',
            'contextId': 'c1',
            'state': 'TASK_STATE_WORKING',
            'ownerKeyUuid': str(KEY_UUID),
            'ownerKeyName': 'alice',
            'ownerGroupUuid': str(GROUP_UUID),
            'ownerGroupName': None,
            'hops': 0,
            'createdAt': 1736330400,
            'updatedAt': 1736330430,
        }
    ]
    services.a2a.get_tasks.assert_awaited_once_with(
        project_uuid=PROJECT_UUID,
        route_names=['agents', 'other'],
        agent_alias='indexer',
        state='TASK_STATE_WORKING',
        params=Params(page=2, size=1),
    )


async def test_tasks_rejects_a_limit_above_100(app, services):
    res = await _get(app, '/a2a/tasks', {'_limit': 101})
    assert res.status_code == 422


async def test_refused_calls_forward_filters_and_paging(app, services):
    request_uuid = UUID('33333333-3333-3333-3333-333333333333')
    refused = A2aRefusedCallDTO(
        timestamp=datetime(2025, 1, 8, 10, 0, tzinfo=timezone.utc),
        request_uuid=request_uuid,
        route_name='agents',
        agent_alias='indexer',
        method='SendMessage',
        hops=5,
        denied='hop_limit',
        key_uuid=KEY_UUID,
        key_name='alice',
        group_uuid=GROUP_UUID,
        group_name='team',
    )
    services.a2a.get_refused_calls = AsyncMock(
        return_value=Page[A2aRefusedCallDTO].create(
            [refused], Params(page=2, size=1), total=3
        )
    )

    res = await _get(
        app,
        '/a2a/refused-calls',
        {'routes': ['agents', 'other'], 'agent': 'indexer', '_page': 2, '_limit': 1},
    )

    assert res.status_code == 200
    body = res.json()
    assert (body['total'], body['page'], body['size'], body['pages']) == (3, 2, 1, 3)
    assert body['items'] == [
        {
            'timestamp': '2025-01-08T10:00:00Z',
            'requestUuid': str(request_uuid),
            'routeName': 'agents',
            'agentAlias': 'indexer',
            'method': 'SendMessage',
            'hops': 5,
            'denied': 'hop_limit',
            'keyUuid': str(KEY_UUID),
            'keyName': 'alice',
            'groupUuid': str(GROUP_UUID),
            'groupName': 'team',
        }
    ]
    services.a2a.get_refused_calls.assert_awaited_once_with(
        project_uuid=PROJECT_UUID,
        route_names=['agents', 'other'],
        agent_alias='indexer',
        params=Params(page=2, size=1),
    )


async def test_refused_calls_reject_a_limit_above_100(app, services):
    res = await _get(app, '/a2a/refused-calls', {'_limit': 101})
    assert res.status_code == 422


async def test_task_detail_is_served_and_unknown_tasks_are_404(app, services):
    detail = A2aTaskDetailDTO(
        task=TASK,
        events=[],
        journey=A2aTaskJourneyDTO(states=[], input_wait_ms=0, input_wait_ongoing=False),
        llm=A2aTaskLlmUsageDTO(calls=1, input_tokens=10, output_tokens=2, cost=0.5),
    )
    services.a2a.get_task_detail = AsyncMock(return_value=detail)

    res = await _get(app, '/a2a/tasks/agents/indexer/t1')

    assert res.status_code == 200
    assert res.json()['llm'] == {
        'calls': 1,
        'inputTokens': 10,
        'outputTokens': 2,
        'cost': 0.5,
    }
    services.a2a.get_task_detail.assert_awaited_once_with(
        PROJECT_UUID, 'agents', 'indexer', 't1'
    )

    services.a2a.get_task_detail = AsyncMock(side_effect=GatewayNotFoundError('no'))
    assert (await _get(app, '/a2a/tasks/agents/indexer/nope')).status_code == 404


async def test_key_usage_forwards_the_window_routes_and_tags(app, services):
    services.a2a.get_key_usage = AsyncMock(
        return_value=Page[A2aKeyUsageDTO].create(
            [
                A2aKeyUsageDTO(
                    key_uuid=KEY_UUID,
                    key_name='alice',
                    group_uuid=GROUP_UUID,
                    group_name='team',
                    counter=3,
                    denied=1,
                    last_call=1736330400,
                )
            ],
            Params(page=1, size=50),
            total=1,
        )
    )

    res = await _get(
        app,
        '/usage/a2a/keys',
        {
            '_from': 1736208000,
            '_to': 1736380800,
            'routes': ['agents'],
            'tags': 'env=prod',
        },
    )

    assert res.status_code == 200
    assert res.json()['items'] == [
        {
            'keyUuid': str(KEY_UUID),
            'keyName': 'alice',
            'groupUuid': str(GROUP_UUID),
            'groupName': 'team',
            'counter': 3,
            'denied': 1,
            'lastCall': 1736330400,
        }
    ]
    services.a2a.get_key_usage.assert_awaited_once_with(
        project_uuid=PROJECT_UUID,
        route_names=['agents'],
        _from=datetime.fromtimestamp(1736208000, timezone.utc),
        _to=datetime.fromtimestamp(1736380800, timezone.utc),
        params=Params(page=1, size=50),
        tags=['env=prod'],
    )


@pytest.mark.parametrize(
    'path',
    [
        '/a2a/tasks',
        '/a2a/tasks/agents/indexer/t1',
        '/a2a/refused-calls',
        '/usage/a2a/keys',
    ],
)
async def test_an_unknown_project_is_404(app, services, path):
    services.project.validate_exists = AsyncMock(
        side_effect=ProjectNotFoundError('missing')
    )
    assert (await _get(app, path)).status_code == 404


class _EndOfStream(Exception):
    pass


async def _stream(app, path, params=None) -> Any:
    """Open a stream and return the JSON payload of its first event."""

    async def sleep(*_):
        await asyncio.sleep(0.05)
        raise _EndOfStream

    with patch(ROUTE_ASYNCIO, SimpleNamespace(sleep=sleep)):
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            with anyio.fail_after(5):
                async with client.stream(
                    'GET', f'{PROJECT_BASE}{path}', params=params
                ) as response:
                    assert response.status_code == 200
                    assert 'text/event-stream' in response.headers['content-type']
                    async for line in response.aiter_lines():
                        if line.startswith('data:'):
                            return json.loads(line[len('data:') :])
    raise AssertionError('no event')


@pytest.mark.parametrize(
    ('path', 'query', 'group_by', 'entity_value'),
    [
        ('/routes/a2a/agents/stream', {}, 'agents', None),
        ('/routes/a2a/agents/stream', {'group_by': 'keys'}, 'keys', None),
        ('/routes/a2a/agents/agent/indexer/stream', {}, 'agents', 'indexer'),
        (
            f'/routes/a2a/agents/group/{GROUP_UUID}/stream',
            {},
            'groups',
            str(GROUP_UUID),
        ),
        (f'/routes/a2a/agents/key/{KEY_UUID}/stream', {}, 'keys', str(KEY_UUID)),
    ],
)
async def test_chart_streams_send_the_chart_of_each_tick(
    app, services, path, query, group_by, entity_value
):
    services.a2a.get_chart_data = AsyncMock(return_value=CHART)

    payload = await _stream(app, path, {'_gte': 3600, 'routes': ['agents'], **query})

    assert payload == CHART.model_dump(by_alias=True)
    kwargs = services.a2a.get_chart_data.call_args.kwargs
    assert (kwargs['group_by'], kwargs['entity_value']) == (group_by, entity_value)
    assert kwargs['route_names'] == ['agents']
    assert kwargs['_from'] is not None


async def test_a_stream_of_an_unknown_project_fails_before_it_opens(app, services):
    services.project.validate_exists = AsyncMock(
        side_effect=ProjectNotFoundError('missing')
    )
    res = await _get(app, '/routes/a2a/agents/stream')
    assert res.status_code == 404
