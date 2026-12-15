import datetime as dt
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

from fastapi_pagination import Page, Params
import pytest

from radicalbit_ai_gateway.a2a_proxy.errors import A2aUpstreamError
from radicalbit_ai_gateway.db.dao.a2a_task_dao import A2aTaskDAO
from radicalbit_ai_gateway.db.dao.event_dao import EventDAO
from radicalbit_ai_gateway.db.dao.request_event_dao import RequestEventDAO
from radicalbit_ai_gateway.db.tables.a2a_task_table import A2aTask
from radicalbit_ai_gateway.models.a2a_agent import A2aAgent
from radicalbit_ai_gateway.models.gateway_config import GatewayConfig
from radicalbit_ai_gateway.services.a2a_catalog_service import A2aCatalogService
from radicalbit_ai_gateway.services.a2a_task_service import (
    LLM_CALLS_LIMIT,
    TASK_EVENTS_SLACK,
    A2aTaskService,
    task_journey,
)
from radicalbit_ai_gateway.utils.exceptions import GatewayNotFoundError

PROJECT_UUID = UUID('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa')
KEY_UUID = UUID('660e8400-e29b-41d4-a716-446655440003')
GROUP_UUID = UUID('550e8400-e29b-41d4-a716-446655440003')
CREATED = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
SINCE = CREATED - TASK_EVENTS_SLACK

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


def _at(seconds: float) -> dt.datetime:
    return CREATED + dt.timedelta(seconds=seconds)


def _service() -> A2aTaskService:
    return A2aTaskService(
        task_dao=MagicMock(spec_set=A2aTaskDAO),
        event_dao=MagicMock(spec_set=EventDAO),
        request_event_dao=MagicMock(spec_set=RequestEventDAO),
        catalog=MagicMock(spec_set=A2aCatalogService),
    )


def _config(agents_by_route: dict[str, list[A2aAgent]]) -> MagicMock:
    config = MagicMock(spec=GatewayConfig)
    config.routes = dict.fromkeys(agents_by_route)
    config.get_route_a2a_agents.side_effect = agents_by_route.__getitem__
    return config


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


def _row(**fields) -> SimpleNamespace:
    """Stand in for a DAO row, which is a SQLAlchemy `Row`."""
    row = SimpleNamespace(**fields)
    row._asdict = lambda: dict(fields)
    return row


def _status(
    seconds: float, state: str, method: str = 'SendStreamingMessage', request=None
) -> SimpleNamespace:
    return _row(
        timestamp=_at(seconds), state=state, request_uuid=request, method=method
    )


def _request(ended_at: dt.datetime, duration_ms: float, is_streaming: bool):
    return _row(timestamp=ended_at, duration_ms=duration_ms, is_streaming=is_streaming)


def _llm_usage(calls=0, input_tokens=0, output_tokens=0, cost=Decimal(0)):
    return _row(
        calls=calls, input_tokens=input_tokens, output_tokens=output_tokens, cost=cost
    )


def _detail_service(
    events=(), statuses=(), request=None, llm=None, llm_calls=()
) -> A2aTaskService:
    service = _service()
    service.task_dao.get_with_owner_names = AsyncMock(
        return_value=(_task(), 'alice', 'team')
    )
    service.event_dao.get_a2a_task_events = AsyncMock(return_value=list(events))
    service.event_dao.get_a2a_task_statuses = AsyncMock(return_value=list(statuses))
    service.event_dao.get_a2a_task_llm_usage = AsyncMock(
        return_value=llm or _llm_usage()
    )
    service.event_dao.get_a2a_task_llm_calls = AsyncMock(return_value=list(llm_calls))
    service.request_event_dao.get_request = AsyncMock(return_value=request)
    return service


async def _detail(service: A2aTaskService):
    return await service.get_task_detail(
        project_uuid=PROJECT_UUID,
        route_name='agents',
        agent_alias='indexer',
        task_id='t1',
    )


async def test_agents_lists_each_route_with_its_agents_and_their_cards():
    service = _service()
    service.catalog.card = AsyncMock(return_value=CARD)

    res = await service.get_agents(
        'http://gw/', 'proj', _config({'agents': [INDEXER], 'chat': []})
    )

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
                }
            ],
        }
    ]
    service.catalog.card.assert_awaited_once_with(
        'http://gw/', 'proj', 'agents', INDEXER
    )


async def test_an_agent_whose_card_cannot_be_read_is_listed_unreachable():
    service = _service()
    service.catalog.card = AsyncMock(side_effect=A2aUpstreamError('ghost', 'down'))

    [route] = await service.get_agents(
        'http://gw/', 'proj', _config({'agents': [GHOST]})
    )

    assert route.agents[0].model_dump(by_alias=True) == {
        'alias': 'ghost',
        'url': 'http://ghost:9103',
        'reachable': False,
        'card': None,
    }


async def test_agents_propagates_an_unexpected_card_error():
    service = _service()
    service.catalog.card = AsyncMock(side_effect=RuntimeError('boom'))

    with pytest.raises(RuntimeError):
        await service.get_agents('http://gw/', 'proj', _config({'agents': [INDEXER]}))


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


async def test_tasks_pass_every_filter_to_the_dao():
    service = _service()
    params = Params(page=1, size=50)
    service.task_dao.list_paginated = AsyncMock(
        return_value=Page.create([], params, total=0)
    )

    await service.get_tasks(
        PROJECT_UUID, ['agents'], 'indexer', 'TASK_STATE_WORKING', params
    )

    service.task_dao.list_paginated.assert_awaited_once_with(
        project_uuid=PROJECT_UUID,
        route_names=['agents'],
        agent_alias='indexer',
        state='TASK_STATE_WORKING',
        params=params,
    )


async def test_refused_calls_rows_become_dtos_in_the_dao_page_envelope():
    service = _service()
    params = Params(page=2, size=1)
    request_uuid = uuid4()
    row = _row(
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
    service.event_dao.get_a2a_refused_calls_paginated = AsyncMock(
        return_value=Page.create([row], params, total=3)
    )

    res = await service.get_refused_calls(PROJECT_UUID, None, None, None, None, params)

    assert (res.total, res.page, res.size) == (3, 2, 1)
    assert res.items[0].model_dump(by_alias=True) == {
        'timestamp': int(CREATED.timestamp()),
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


async def test_refused_calls_pass_every_filter_to_the_dao():
    service = _service()
    params = Params(page=1, size=50)
    _to = CREATED + dt.timedelta(hours=1)
    service.event_dao.get_a2a_refused_calls_paginated = AsyncMock(
        return_value=Page.create([], params, total=0)
    )

    await service.get_refused_calls(
        project_uuid=PROJECT_UUID,
        route_names=['agents'],
        agent_alias='indexer',
        _from=CREATED,
        _to=_to,
        params=params,
        tags=['env=prod'],
    )

    service.event_dao.get_a2a_refused_calls_paginated.assert_awaited_once_with(
        project_uuid=PROJECT_UUID,
        route_names=['agents'],
        agent_alias='indexer',
        _from=CREATED,
        _to=_to,
        params=params,
        tags=['env=prod'],
    )


async def test_task_detail_of_an_unknown_task_is_not_found():
    service = _service()
    service.task_dao.get_with_owner_names = AsyncMock(return_value=None)

    with pytest.raises(GatewayNotFoundError):
        await _detail(service)


async def test_task_detail_carries_the_task_with_its_owner_names():
    res = await _detail(_detail_service())

    assert (res.task.task_id, res.task.owner_key_name, res.task.owner_group_name) == (
        't1',
        'alice',
        'team',
    )


async def test_task_detail_lists_the_invocations_that_named_the_task():
    request_uuid = uuid4()
    event = _row(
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

    res = await _detail(_detail_service(events=[event]))

    assert [e.model_dump(by_alias=True) for e in res.events] == [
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


async def test_task_detail_journey_is_built_from_the_state_changes():
    request_uuid = uuid4()
    service = _detail_service(
        statuses=[
            _status(0, 'TASK_STATE_WORKING', request=request_uuid),
            _status(5, 'TASK_STATE_COMPLETED', request=request_uuid),
        ]
    )

    res = await _detail(service)

    assert [
        (s.state, s.entered_at, s.duration_ms, s.request_uuid)
        for s in res.journey.states
    ] == [
        ('TASK_STATE_WORKING', _at(0), 5000, request_uuid),
        ('TASK_STATE_COMPLETED', _at(5), None, request_uuid),
    ]


async def test_task_detail_sums_the_llm_usage_and_lists_its_calls():
    llm_request = uuid4()
    service = _detail_service(
        llm=_llm_usage(
            calls=2, input_tokens=110.0, output_tokens=25.0, cost=Decimal('0.36')
        ),
        llm_calls=[
            _row(
                timestamp=_at(1),
                request_uuid=llm_request,
                model='gpt-4o',
                input_tokens=110.0,
                output_tokens=25.0,
                cost=Decimal('0.000171'),
            )
        ],
    )

    res = await _detail(service)

    assert res.llm.model_dump(by_alias=True) == {
        'calls': 2,
        'inputTokens': 110,
        'outputTokens': 25,
        'cost': 0.36,
        'items': [
            {
                'timestamp': int(_at(1).timestamp()),
                'requestUuid': llm_request,
                'model': 'gpt-4o',
                'inputTokens': 110,
                'outputTokens': 25,
                'cost': 0.000171,
            }
        ],
    }


async def test_task_detail_reads_the_events_since_before_the_task_was_created():
    service = _detail_service()
    events = service.event_dao.get_a2a_task_events = AsyncMock(return_value=[])
    statuses = service.event_dao.get_a2a_task_statuses = AsyncMock(return_value=[])
    llm = service.event_dao.get_a2a_task_llm_usage = AsyncMock(
        return_value=_llm_usage()
    )
    llm_calls = service.event_dao.get_a2a_task_llm_calls = AsyncMock(return_value=[])

    await _detail(service)

    task = {'route_name': 'agents', 'agent_alias': 'indexer', 'task_id': 't1'}
    events.assert_awaited_once_with(project_uuid=PROJECT_UUID, since=SINCE, **task)
    statuses.assert_awaited_once_with(project_uuid=PROJECT_UUID, since=SINCE, **task)
    llm.assert_awaited_once_with(project_uuid=PROJECT_UUID, task_id='t1', since=SINCE)
    llm_calls.assert_awaited_once_with(
        project_uuid=PROJECT_UUID, task_id='t1', since=SINCE, limit=LLM_CALLS_LIMIT
    )


async def test_a_task_first_seen_in_a_blocking_call_is_observed_after_the_call_arrived():
    # The SendMessage reached the gateway at 10s, answered at 12.5s; the task
    # was seen COMPLETED in its response, at 12.4s
    request = uuid4()
    service = _detail_service(
        statuses=[
            _status(12.4, 'TASK_STATE_COMPLETED', method='SendMessage', request=request)
        ],
        request=_request(_at(12.5), duration_ms=2500.0, is_streaming=False),
    )

    res = await _detail(service)

    assert res.journey.states[0].observed_after_ms == 2400


async def test_a_send_message_first_state_looks_up_its_call_by_request():
    request = uuid4()
    service = _detail_service(
        statuses=[
            _status(0, 'TASK_STATE_COMPLETED', method='SendMessage', request=request)
        ]
    )
    get_request = service.request_event_dao.get_request = AsyncMock(return_value=None)

    await _detail(service)

    get_request.assert_awaited_once_with(
        project_uuid=PROJECT_UUID, request_uuid=request
    )


async def test_a_task_first_seen_in_a_streamed_call_has_no_hidden_time():
    service = _detail_service(
        statuses=[_status(0, 'TASK_STATE_WORKING', method='SendStreamingMessage')],
        request=_request(_at(6), duration_ms=6000.0, is_streaming=True),
    )

    res = await _detail(service)

    assert res.journey.states[0].observed_after_ms is None


async def test_only_a_send_message_first_state_looks_for_its_call():
    service = _detail_service(
        statuses=[_status(0, 'TASK_STATE_WORKING', method='GetTask', request=uuid4())]
    )
    get_request = service.request_event_dao.get_request = AsyncMock(return_value=None)

    await _detail(service)

    get_request.assert_not_awaited()


async def test_a_first_state_whose_call_is_not_recorded_yet_has_no_hidden_time():
    service = _detail_service(
        statuses=[
            _status(0, 'TASK_STATE_COMPLETED', method='SendMessage', request=uuid4())
        ]
    )

    res = await _detail(service)

    assert res.journey.states[0].observed_after_ms is None


def test_journey_states_last_until_the_next_and_waits_are_summed():
    journey = task_journey(
        [
            (_at(0), 'TASK_STATE_SUBMITTED', None),
            (_at(1), 'TASK_STATE_WORKING', None),
            (_at(4), 'TASK_STATE_INPUT_REQUIRED', None),
            (_at(64), 'TASK_STATE_WORKING', None),
            (_at(70), 'TASK_STATE_AUTH_REQUIRED', None),
            (_at(80), 'TASK_STATE_WORKING', None),
            (_at(82), 'TASK_STATE_COMPLETED', None),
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


def test_journey_states_seen_as_they_came_have_no_hidden_time():
    journey = task_journey(
        [(_at(0), 'TASK_STATE_WORKING', None), (_at(1), 'TASK_STATE_COMPLETED', None)],
        now=_at(10),
    )

    assert [s.observed_after_ms for s in journey.states] == [None, None]


def test_each_state_names_the_call_it_was_seen_in():
    first, answer = uuid4(), uuid4()
    journey = task_journey(
        [
            (_at(0), 'TASK_STATE_INPUT_REQUIRED', first),
            (_at(30), 'TASK_STATE_WORKING', answer),
        ],
        now=_at(100),
    )

    assert [s.request_uuid for s in journey.states] == [first, answer]


def test_a_first_state_seen_in_a_blocking_call_is_observed_after_its_arrival():
    journey = task_journey(
        [(_at(3), 'TASK_STATE_COMPLETED', None)],
        now=_at(100),
        call_arrived_at=_at(1),
    )

    assert [s.observed_after_ms for s in journey.states] == [2000]


def test_a_call_arrival_after_the_first_state_counts_no_hidden_time():
    journey = task_journey(
        [(_at(3), 'TASK_STATE_COMPLETED', None)],
        now=_at(100),
        call_arrived_at=_at(4),
    )

    assert journey.states[0].observed_after_ms == 0


def test_a_task_still_waiting_counts_its_wait_up_to_now():
    journey = task_journey(
        [
            (_at(0), 'TASK_STATE_INPUT_REQUIRED', None),
            (_at(30), 'TASK_STATE_WORKING', None),
            (_at(40), 'TASK_STATE_INPUT_REQUIRED', None),
        ],
        now=_at(100),
    )

    assert (journey.input_wait_ms, journey.input_wait_ongoing) == (90000, True)


def test_the_current_state_has_no_duration():
    journey = task_journey(
        [(_at(0), 'TASK_STATE_INPUT_REQUIRED', None)],
        now=_at(100),
    )

    assert journey.states[-1].duration_ms is None


def test_a_task_without_state_changes_has_an_empty_journey():
    journey = task_journey([], now=_at(0))

    assert (journey.states, journey.input_wait_ms, journey.input_wait_ongoing) == (
        [],
        0,
        False,
    )
