import datetime as dt
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

from fastapi_pagination import Page, Params
import pytest

from radicalbit_ai_gateway.db.dao.a2a_event_dao import A2aEventDAO
from radicalbit_ai_gateway.db.dao.a2a_task_dao import A2aTaskDAO
from radicalbit_ai_gateway.db.models.event import InvocationChartDataPoint
from radicalbit_ai_gateway.db.tables.a2a_task_table import A2aTask
from radicalbit_ai_gateway.models.a2a_agent import A2aAgent
from radicalbit_ai_gateway.services.a2a_admin_service import (
    TASK_EVENTS_SLACK,
    A2aAdminService,
    task_journey,
)
from radicalbit_ai_gateway.services.a2a_catalog_service import (
    A2aAgentUnreachableError,
    A2aCatalogService,
)
from radicalbit_ai_gateway.services.group_service import GroupService
from radicalbit_ai_gateway.services.key_service import KeyService
from radicalbit_ai_gateway.utils.exceptions import GatewayNotFoundError

PROJECT_UUID = UUID('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa')
KEY_UUID = UUID('660e8400-e29b-41d4-a716-446655440003')
GROUP_UUID = UUID('550e8400-e29b-41d4-a716-446655440003')
CREATED = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
BUCKET_0 = CREATED
BUCKET_1 = CREATED + dt.timedelta(hours=1)

INDEXER = A2aAgent(alias='indexer', url='http://indexer:9101')
GHOST = A2aAgent(alias='ghost', url='http://ghost:9103')
CARD = {
    'name': 'Indexer',
    'description': 'Indexes contracts',
    'version': '1.0.0',
    'capabilities': {'streaming': True},
    'skills': [
        {'id': 'index', 'name': 'Index', 'description': 'Index docs', 'tags': ['a']}
    ],
}


def _service() -> A2aAdminService:
    return A2aAdminService(
        task_dao=MagicMock(spec_set=A2aTaskDAO),
        event_dao=MagicMock(spec_set=A2aEventDAO),
        catalog=MagicMock(spec_set=A2aCatalogService),
        key_service=MagicMock(spec_set=KeyService),
        group_service=MagicMock(spec_set=GroupService),
    )


def _task(task_id: str = 't1') -> A2aTask:
    return A2aTask(
        project_uuid=PROJECT_UUID,
        route_name='agents',
        agent_alias='indexer',
        task_id=task_id,
        context_id='c1',
        state='TASK_STATE_WORKING',
        owner_key_uuid=KEY_UUID,
        owner_group_uuid=GROUP_UUID,
        hops=1,
        created_at=CREATED,
        updated_at=CREATED + dt.timedelta(seconds=30),
    )


async def test_agents_lists_routes_with_agents_and_marks_unreachable_ones():
    service = _service()

    async def card(base_url, project_name, route_name, agent):
        if agent is GHOST:
            raise A2aAgentUnreachableError('down')
        return CARD

    service.catalog.card = AsyncMock(side_effect=card)
    config = MagicMock()
    config.routes = {'agents': None, 'chat': None}
    config.get_route_a2a_agents = lambda route: (
        [INDEXER, GHOST] if route == 'agents' else []
    )

    res = await service.get_agents('http://gw/', 'proj', config)

    assert [r.model_dump(by_alias=True) for r in res] == [
        {
            'routeName': 'agents',
            'agents': [
                {
                    'alias': 'indexer',
                    'url': 'http://indexer:9101',
                    'reachable': True,
                    'card': {
                        'name': 'Indexer',
                        'description': 'Indexes contracts',
                        'version': '1.0.0',
                        'streaming': True,
                        'pushNotifications': False,
                        'skills': [
                            {
                                'id': 'index',
                                'name': 'Index',
                                'description': 'Index docs',
                                'tags': ['a'],
                            }
                        ],
                    },
                },
                {
                    'alias': 'ghost',
                    'url': 'http://ghost:9103',
                    'reachable': False,
                    'card': None,
                },
            ],
        }
    ]
    service.catalog.card.assert_any_await('http://gw/', 'proj', 'agents', INDEXER)


async def test_agents_propagates_an_unexpected_card_error():
    service = _service()
    service.catalog.card = AsyncMock(side_effect=RuntimeError('boom'))
    config = MagicMock()
    config.routes = {'agents': None}
    config.get_route_a2a_agents = lambda route: [INDEXER]

    with pytest.raises(RuntimeError):
        await service.get_agents('http://gw/', 'proj', config)


async def test_tasks_rows_become_dtos_in_the_dao_page_envelope():
    service = _service()
    params = Params(page=2, size=1)
    service.task_dao.list_paginated = AsyncMock(
        return_value=Page.create([(_task(), 'alice', None)], params, total=3)
    )

    res = await service.get_tasks(PROJECT_UUID, ['agents'], 'indexer', None, params)

    assert (res.total, res.page, res.size) == (3, 2, 1)
    assert res.items[0].model_dump(by_alias=True) == {
        'routeName': 'agents',
        'agentAlias': 'indexer',
        'taskId': 't1',
        'contextId': 'c1',
        'state': 'TASK_STATE_WORKING',
        'ownerKeyUuid': KEY_UUID,
        'ownerKeyName': 'alice',
        'ownerGroupUuid': GROUP_UUID,
        'ownerGroupName': None,
        'hops': 1,
        'createdAt': int(CREATED.timestamp()),
        'updatedAt': int(CREATED.timestamp()) + 30,
    }
    service.task_dao.list_paginated.assert_awaited_once_with(
        PROJECT_UUID, ['agents'], 'indexer', None, params
    )


async def test_task_detail_joins_events_and_llm_usage_since_before_creation():
    service = _service()
    service.task_dao.get_with_owner_names = AsyncMock(
        return_value=(_task(), 'alice', 'team')
    )
    request_uuid = uuid4()
    event = SimpleNamespace(
        timestamp=CREATED,
        request_uuid=request_uuid,
        method='SendMessage',
        key_uuid=KEY_UUID,
        key_name='bob',
        group_name='team',
        state='',
        hops=0,
        denied='hop_limit',
    )
    event._asdict = lambda: dict(vars(event))
    service.event_dao.get_task_events = AsyncMock(return_value=[event])
    service.event_dao.get_task_statuses = AsyncMock(
        return_value=[
            SimpleNamespace(timestamp=CREATED, state='TASK_STATE_WORKING'),
            SimpleNamespace(
                timestamp=CREATED + dt.timedelta(seconds=5),
                state='TASK_STATE_COMPLETED',
            ),
        ]
    )
    service.event_dao.get_task_llm_usage = AsyncMock(
        return_value=SimpleNamespace(
            calls=2, input_tokens=110.0, output_tokens=25.0, cost=Decimal('0.36')
        )
    )

    res = await service.get_task_detail(PROJECT_UUID, 'agents', 'indexer', 't1')

    dumped = res.model_dump(by_alias=True)
    assert dumped['task']['ownerGroupName'] == 'team'
    assert dumped['events'] == [
        {
            'timestamp': CREATED,
            'requestUuid': request_uuid,
            'method': 'SendMessage',
            'keyUuid': KEY_UUID,
            'keyName': 'bob',
            'groupName': 'team',
            'state': '',
            'hops': 0,
            'denied': 'hop_limit',
        }
    ]
    assert dumped['journey'] == {
        'states': [
            {
                'state': 'TASK_STATE_WORKING',
                'enteredAt': CREATED,
                'durationMs': 5000,
            },
            {
                'state': 'TASK_STATE_COMPLETED',
                'enteredAt': CREATED + dt.timedelta(seconds=5),
                'durationMs': None,
            },
        ],
        'inputWaitMs': 0,
        'inputWaitOngoing': False,
    }
    assert dumped['llm'] == {
        'calls': 2,
        'inputTokens': 110,
        'outputTokens': 25,
        'cost': 0.36,
    }
    since = CREATED - TASK_EVENTS_SLACK
    service.event_dao.get_task_events.assert_awaited_once_with(
        PROJECT_UUID, 'agents', 'indexer', 't1', since
    )
    service.event_dao.get_task_statuses.assert_awaited_once_with(
        PROJECT_UUID, 'agents', 'indexer', 't1', since
    )
    service.event_dao.get_task_llm_usage.assert_awaited_once_with(
        PROJECT_UUID, 't1', since
    )


def _at(seconds: int) -> dt.datetime:
    return CREATED + dt.timedelta(seconds=seconds)


def test_journey_states_last_until_the_next_and_waits_are_summed():
    journey = task_journey(
        [
            (_at(0), 'TASK_STATE_SUBMITTED'),
            (_at(1), 'TASK_STATE_WORKING'),
            (_at(4), 'TASK_STATE_INPUT_REQUIRED'),
            (_at(64), 'TASK_STATE_WORKING'),
            (_at(70), 'TASK_STATE_AUTH_REQUIRED'),
            (_at(80), 'TASK_STATE_WORKING'),
            (_at(82), 'TASK_STATE_COMPLETED'),
        ],
        now=_at(1000),
    )

    assert [(s.state, s.entered_at, s.duration_ms) for s in journey.states] == [
        ('TASK_STATE_SUBMITTED', _at(0), 1000),
        ('TASK_STATE_WORKING', _at(1), 3000),
        ('TASK_STATE_INPUT_REQUIRED', _at(4), 60000),
        ('TASK_STATE_WORKING', _at(64), 6000),
        ('TASK_STATE_AUTH_REQUIRED', _at(70), 10000),
        ('TASK_STATE_WORKING', _at(80), 2000),
        ('TASK_STATE_COMPLETED', _at(82), None),  # current: open-ended
    ]
    assert (journey.input_wait_ms, journey.input_wait_ongoing) == (70000, False)


def test_a_task_still_waiting_counts_its_wait_up_to_now():
    journey = task_journey(
        [
            (_at(0), 'TASK_STATE_INPUT_REQUIRED'),
            (_at(30), 'TASK_STATE_WORKING'),
            (_at(40), 'TASK_STATE_INPUT_REQUIRED'),
        ],
        now=_at(100),
    )

    assert journey.states[-1].duration_ms is None
    assert (journey.input_wait_ms, journey.input_wait_ongoing) == (90000, True)


def test_a_task_without_state_changes_has_an_empty_journey():
    journey = task_journey([], now=_at(0))

    assert (journey.states, journey.input_wait_ms, journey.input_wait_ongoing) == (
        [],
        0,
        False,
    )


async def test_refused_calls_rows_become_dtos_in_the_dao_page_envelope():
    service = _service()
    params = Params(page=2, size=1)
    request_uuid = uuid4()
    row = SimpleNamespace(
        timestamp=CREATED,
        request_uuid=request_uuid,
        route_name='agents',
        agent_alias='indexer',
        method='SendMessage',
        hops=5,
        denied='hop_limit',
        key_uuid=KEY_UUID,
        key_name='bob',
        group_uuid=GROUP_UUID,
        group_name='team',
    )
    row._asdict = lambda: dict(vars(row))
    service.event_dao.get_refused_calls_paginated = AsyncMock(
        return_value=Page.create([row], params, total=3)
    )

    res = await service.get_refused_calls(PROJECT_UUID, ['agents'], 'indexer', params)

    assert (res.total, res.page, res.size) == (3, 2, 1)
    assert res.items[0].model_dump(by_alias=True) == {
        'timestamp': CREATED,
        'requestUuid': request_uuid,
        'routeName': 'agents',
        'agentAlias': 'indexer',
        'method': 'SendMessage',
        'hops': 5,
        'denied': 'hop_limit',
        'keyUuid': KEY_UUID,
        'keyName': 'bob',
        'groupUuid': GROUP_UUID,
        'groupName': 'team',
    }
    service.event_dao.get_refused_calls_paginated.assert_awaited_once_with(
        PROJECT_UUID, ['agents'], 'indexer', params
    )


async def test_task_detail_of_an_unknown_task_is_not_found():
    service = _service()
    service.task_dao.get_with_owner_names = AsyncMock(return_value=None)

    with pytest.raises(GatewayNotFoundError):
        await service.get_task_detail(PROJECT_UUID, 'agents', 'indexer', 'nope')


async def test_key_usage_rows_become_dtos_in_the_dao_page_envelope():
    service = _service()
    params = Params(page=1, size=50)
    row = SimpleNamespace(
        key_uuid=KEY_UUID,
        key_name='alice',
        group_uuid=GROUP_UUID,
        group_name='team',
        counter=4,
        denied=1,
        last_call=CREATED,
    )
    service.event_dao.get_key_usage_paginated = AsyncMock(
        return_value=Page.create([row], params, total=1)
    )

    res = await service.get_key_usage(PROJECT_UUID, None, None, None, params)

    assert res.total == 1
    assert res.items[0].model_dump(by_alias=True) == {
        'keyUuid': KEY_UUID,
        'keyName': 'alice',
        'groupUuid': GROUP_UUID,
        'groupName': 'team',
        'counter': 4,
        'denied': 1,
        'lastCall': int(CREATED.timestamp()),
    }


def _point(bucket, value: str, n: int) -> InvocationChartDataPoint:
    return InvocationChartDataPoint(bucket=bucket, group_by_value=value, value=n)


async def test_chart_zero_fills_one_series_per_agent():
    service = _service()
    service.event_dao.get_chart_data = AsyncMock(
        return_value=[
            _point(BUCKET_0, 'pdf', 1),
            _point(BUCKET_0, 'indexer', 2),
            _point(BUCKET_1, 'indexer', 3),
        ]
    )

    res = await service.get_chart_data(PROJECT_UUID, None, BUCKET_0, BUCKET_1)

    assert res.model_dump(by_alias=True) == {
        'granularity': 'hours',
        'timestamp': [int(BUCKET_0.timestamp()), int(BUCKET_1.timestamp())],
        'data': [
            {'name': 'indexer', 'uuid': None, 'data': [2, 3]},
            {'name': 'pdf', 'uuid': None, 'data': [1, 0]},
        ],
        'total': 6,
    }
    kwargs = service.event_dao.get_chart_data.call_args.kwargs
    assert (kwargs['series_column'], kwargs['entity']) == ('A2A_AGENT', None)


async def test_chart_of_one_agent_splits_by_method():
    service = _service()
    service.event_dao.get_chart_data = AsyncMock(
        return_value=[_point(BUCKET_0, 'SendMessage', 1)]
    )

    res = await service.get_chart_data(
        PROJECT_UUID, None, BUCKET_0, BUCKET_1, 'agents', 'indexer'
    )

    assert [(s.name, s.data) for s in res.data] == [('SendMessage', [1, 0])]
    kwargs = service.event_dao.get_chart_data.call_args.kwargs
    assert kwargs['series_column'] == 'A2A_METHOD'
    assert kwargs['entity'] == ('A2A_AGENT', 'indexer')


async def test_chart_by_keys_resolves_names_and_labels_deleted_keys():
    service = _service()
    deleted = UUID(int=7)
    service.event_dao.get_chart_data = AsyncMock(
        return_value=[
            _point(BUCKET_0, str(KEY_UUID), 1),
            _point(BUCKET_0, str(deleted), 1),
        ]
    )
    service.key_service.get_names_by_uuids = AsyncMock(return_value={KEY_UUID: 'alice'})

    res = await service.get_chart_data(
        PROJECT_UUID, None, BUCKET_0, BUCKET_1, group_by='keys'
    )

    assert [(s.name, s.uuid) for s in res.data] == [
        (f'Deleted Key ({str(deleted)[:8]})', deleted),
        ('alice', KEY_UUID),
    ]
    assert service.event_dao.get_chart_data.call_args.kwargs['series_column'] == (
        'API_KEY_UUID'
    )


async def test_chart_of_one_group_is_its_own_series():
    service = _service()
    service.event_dao.get_chart_data = AsyncMock(
        return_value=[_point(BUCKET_0, str(GROUP_UUID), 2)]
    )
    service.group_service.get_names_by_uuids = AsyncMock(
        return_value={GROUP_UUID: 'team'}
    )

    res = await service.get_chart_data(
        PROJECT_UUID, None, BUCKET_0, BUCKET_1, 'groups', str(GROUP_UUID)
    )

    assert [(s.name, s.uuid, s.data) for s in res.data] == [
        ('team', GROUP_UUID, [2, 0])
    ]
    kwargs = service.event_dao.get_chart_data.call_args.kwargs
    assert kwargs['series_column'] == 'GROUP_UUID'
    assert kwargs['entity'] == ('GROUP_UUID', str(GROUP_UUID))


async def test_chart_without_rows_is_empty():
    service = _service()
    service.event_dao.get_chart_data = AsyncMock(return_value=[])

    res = await service.get_chart_data(PROJECT_UUID, None, BUCKET_0, BUCKET_1)

    assert (res.timestamp, res.data, res.total) == ([], [], 0)
