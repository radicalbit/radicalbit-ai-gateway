"""A2A task reads over the `event` table, against a real ClickHouse: a task's
invocations and state changes, the calls refused before any task existed,
and the LLM requests tagged with a task.
"""

import datetime as dt
import uuid

from fastapi_pagination import Params
from typing_extensions import override

from tests.common import db_mock
from tests.common.db_integration_ch import DatabaseIntegrationClickhouse

from radicalbit_ai_gateway.db.dao.event_dao import EventDAO

PROJECT_A = uuid.UUID('11111111-1111-1111-1111-111111111111')
PROJECT_B = uuid.UUID('22222222-2222-2222-2222-222222222222')
KEY_1 = uuid.UUID(int=1)
KEY_2 = uuid.UUID(int=2)
GROUP_1 = uuid.UUID(int=101)
GROUP_2 = uuid.UUID(int=102)

BASE_TIME = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
SINCE = BASE_TIME - dt.timedelta(days=1)
BEFORE_SINCE = SINCE - dt.timedelta(days=1)


def _at(seconds: float) -> dt.datetime:
    return BASE_TIME + dt.timedelta(seconds=seconds)


def a2a_event(
    project_uuid: uuid.UUID = PROJECT_A,
    api_key_uuid: uuid.UUID = KEY_1,
    api_key_name: str = 'key-one',
    group_uuid: uuid.UUID = GROUP_1,
    group_name: str = 'group-one',
    route_name: str = 'agents',
    timestamp: dt.datetime = BASE_TIME,
    event_type: str = 'A2A_INVOCATION',
    tags: list[str] | None = None,
    request_uuid: uuid.UUID | None = None,
    a2a_method: str = 'SendMessage',
    a2a_agent: str = 'indexer',
    a2a_task_id: str = 't1',
    a2a_state: str = '',
    a2a_hops: int = 0,
    a2a_denied: str = '',
):
    return db_mock.get_sample_event(
        request_uuid=request_uuid,
        event_type=event_type,
        project_uuid=project_uuid,
        api_key_uuid=api_key_uuid,
        api_key_name=api_key_name,
        group_uuid=group_uuid,
        group_name=group_name,
        route_name=route_name,
        timestamp=timestamp,
        tags=tags,
        a2a_method=a2a_method,
        a2a_agent=a2a_agent,
        a2a_task_id=a2a_task_id,
        a2a_state=a2a_state,
        a2a_hops=a2a_hops,
        a2a_denied=a2a_denied,
    )


def status(**kwargs):
    return a2a_event(event_type='A2A_TASK_STATUS', **kwargs)


def refused(a2a_denied: str = 'invalid', **kwargs):
    return a2a_event(a2a_task_id='', a2a_denied=a2a_denied, **kwargs)


def llm_event(
    event_type: str,
    request_uuid: uuid.UUID,
    value: int = 1,
    cost: float = 0.0,
    tags: list[str] | None = None,
    project_uuid: uuid.UUID = PROJECT_A,
    timestamp: dt.datetime = BASE_TIME,
    model_id: str = '',
    is_judge: bool = False,
):
    return db_mock.get_sample_event(
        model_id=model_id,
        is_judge=is_judge,
        event_type=event_type,
        request_uuid=request_uuid,
        project_uuid=project_uuid,
        value=value,
        cost=cost,
        tags=tags if tags is not None else ['a2a_agent=indexer', 'a2a_task_id=t1'],
        timestamp=timestamp,
    )


class EventDAOA2aTaskTest(DatabaseIntegrationClickhouse):
    @override
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.event_dao = EventDAO(cls.db)

    async def task_events(self):
        return await self.event_dao.get_a2a_task_events(
            project_uuid=PROJECT_A,
            route_name='agents',
            agent_alias='indexer',
            task_id='t1',
            since=SINCE,
        )

    async def task_statuses(self):
        return await self.event_dao.get_a2a_task_statuses(
            project_uuid=PROJECT_A,
            route_name='agents',
            agent_alias='indexer',
            task_id='t1',
            since=SINCE,
        )

    async def refused_calls(
        self,
        route_names: list[str] | None = None,
        agent_alias: str | None = None,
        _from: dt.datetime | None = None,
        _to: dt.datetime | None = None,
        tags: list[str] | None = None,
        page: int = 1,
        size: int = 50,
    ):
        return await self.event_dao.get_a2a_refused_calls_paginated(
            project_uuid=PROJECT_A,
            route_names=route_names,
            agent_alias=agent_alias,
            _from=_from,
            _to=_to,
            params=Params(page=page, size=size),
            tags=tags,
        )

    async def refused_times(self, **kwargs):
        res = await self.refused_calls(**kwargs)
        return res.total, [r.timestamp for r in res.items]

    async def test_task_events_are_the_invocations_naming_the_task_oldest_first(
        self,
    ):
        self.insert(
            [
                a2a_event(timestamp=_at(2), a2a_method='GetTask'),
                a2a_event(timestamp=_at(0)),
                a2a_event(timestamp=_at(1), api_key_uuid=KEY_2, a2a_denied='invalid'),
            ]
        )

        events = await self.task_events()

        assert [(e.timestamp, e.method, e.key_uuid, e.denied) for e in events] == [
            (_at(0), 'SendMessage', KEY_1, ''),
            (_at(1), 'SendMessage', KEY_2, 'invalid'),
            (_at(2), 'GetTask', KEY_1, ''),
        ]

    async def test_a_task_event_carries_the_recorded_caller_state_and_hops(self):
        self.insert([a2a_event(a2a_state='TASK_STATE_WORKING', a2a_hops=1)])

        [event] = await self.task_events()

        assert (
            event.key_name,
            event.group_name,
            event.state,
            event.hops,
        ) == ('key-one', 'group-one', 'TASK_STATE_WORKING', 1)

    async def test_task_events_leave_out_other_tasks_and_older_events(self):
        self.insert(
            [
                a2a_event(a2a_task_id='t2'),
                a2a_event(a2a_agent='pdf'),
                a2a_event(route_name='other'),
                a2a_event(project_uuid=PROJECT_B),
                a2a_event(timestamp=BEFORE_SINCE),
                status(a2a_state='TASK_STATE_WORKING'),
            ]
        )

        assert await self.task_events() == []

    async def test_task_statuses_are_the_state_changes_oldest_first(self):
        self.insert(
            [
                status(timestamp=_at(5), a2a_state='TASK_STATE_WORKING'),
                status(timestamp=_at(0), a2a_state='TASK_STATE_SUBMITTED'),
                status(timestamp=_at(2), a2a_state='TASK_STATE_INPUT_REQUIRED'),
            ]
        )

        statuses = await self.task_statuses()

        assert [(s.timestamp, s.state) for s in statuses] == [
            (_at(0), 'TASK_STATE_SUBMITTED'),
            (_at(2), 'TASK_STATE_INPUT_REQUIRED'),
            (_at(5), 'TASK_STATE_WORKING'),
        ]

    async def test_a_task_status_names_the_call_it_was_seen_in(self):
        answer = uuid.uuid4()
        self.insert(
            [
                status(
                    a2a_state='TASK_STATE_WORKING',
                    request_uuid=answer,
                    a2a_method='SendStreamingMessage',
                )
            ]
        )

        [state] = await self.task_statuses()

        assert (state.request_uuid, state.method) == (answer, 'SendStreamingMessage')

    async def test_task_statuses_leave_out_invocations_other_tasks_and_older_ones(
        self,
    ):
        self.insert(
            [
                # Not a state change: the invocation that observed it
                a2a_event(a2a_state='TASK_STATE_INPUT_REQUIRED'),
                status(a2a_task_id='t2', a2a_state='TASK_STATE_FAILED'),
                status(a2a_agent='pdf', a2a_state='TASK_STATE_FAILED'),
                status(route_name='other', a2a_state='TASK_STATE_FAILED'),
                status(project_uuid=PROJECT_B, a2a_state='TASK_STATE_FAILED'),
                status(timestamp=BEFORE_SINCE, a2a_state='TASK_STATE_FAILED'),
            ]
        )

        assert await self.task_statuses() == []

    async def test_refused_calls_are_the_refusals_naming_no_task_newest_first(
        self,
    ):
        self.insert(
            [
                refused(timestamp=_at(0)),
                refused(timestamp=_at(2)),
                refused(timestamp=_at(1)),
                # Refused but naming a task: in that task's timeline
                a2a_event(a2a_denied='hop_limit'),
                # Forwarded, another event type, another project
                a2a_event(a2a_task_id=''),
                refused(event_type='MCP_INVOCATION'),
                refused(project_uuid=PROJECT_B),
            ]
        )

        assert await self.refused_times() == (3, [_at(2), _at(1), _at(0)])

    async def test_a_refused_call_carries_what_the_event_recorded(self):
        self.insert(
            [
                refused(
                    a2a_method='SendStreamingMessage',
                    api_key_uuid=KEY_2,
                    api_key_name='key-two',
                    group_uuid=GROUP_2,
                    group_name='group-two',
                    a2a_hops=5,
                    a2a_denied='hop_limit',
                )
            ]
        )

        [call] = (await self.refused_calls()).items

        assert (
            call.route_name,
            call.agent_alias,
            call.method,
            call.hops,
            call.denied,
            call.key_uuid,
            call.key_name,
            call.group_uuid,
            call.group_name,
        ) == (
            'agents',
            'indexer',
            'SendStreamingMessage',
            5,
            'hop_limit',
            KEY_2,
            'key-two',
            GROUP_2,
            'group-two',
        )
        assert isinstance(call.request_uuid, uuid.UUID)

    async def test_refused_calls_are_narrowed_by_route(self):
        self.insert(
            [refused(timestamp=_at(0)), refused(timestamp=_at(1), route_name='other')]
        )

        assert await self.refused_times(route_names=['agents']) == (1, [_at(0)])

    async def test_refused_calls_are_narrowed_by_agent(self):
        self.insert(
            [refused(timestamp=_at(0)), refused(timestamp=_at(1), a2a_agent='pdf')]
        )

        assert await self.refused_times(agent_alias='indexer') == (1, [_at(0)])

    async def test_refused_calls_are_narrowed_by_window_and_tags(self):
        self.insert(
            [
                refused(timestamp=_at(0), tags=['env=prod']),
                refused(timestamp=_at(7200), tags=['env=prod']),
                refused(timestamp=_at(1), tags=['env=dev']),
            ]
        )

        assert await self.refused_times(
            _from=_at(0), _to=_at(3600), tags=['env=prod']
        ) == (1, [_at(0)])

    async def test_a_refused_calls_page_holds_the_calls_after_the_previous_ones(
        self,
    ):
        """Paged as the Requests list: the page is read from its own hours."""
        hours = [_at(-3600 * h) for h in range(4)]
        self.insert([refused(timestamp=moment) for moment in hours])

        assert await self.refused_times(page=2, size=2) == (4, hours[2:])

    async def test_a_refused_calls_page_past_the_last_call_is_empty(self):
        self.insert([refused(timestamp=_at(0))])

        assert await self.refused_times(page=2, size=1) == (1, [])

    async def test_task_llm_usage_sums_the_requests_tagged_with_the_task(self):
        r1, r2 = uuid.uuid4(), uuid.uuid4()
        self.insert(
            [
                llm_event('MODEL_INVOCATION', r1),
                llm_event('INPUT_TOKEN_PROCESSED', r1, value=100, cost=0.1),
                llm_event('OUTPUT_TOKEN_PROCESSED', r1, value=20, cost=0.2),
                # A judge of the same request: one call, its tokens count
                llm_event('MODEL_INVOCATION', r1),
                llm_event('INPUT_TOKEN_PROCESSED', r1, value=10, cost=0.01),
                llm_event('MODEL_INVOCATION', r2),
                llm_event('OUTPUT_TOKEN_PROCESSED', r2, value=5, cost=0.05),
                llm_event('CACHE_HIT', r2),
            ]
        )

        usage = await self.event_dao.get_a2a_task_llm_usage(
            project_uuid=PROJECT_A, task_id='t1', since=SINCE
        )

        assert (usage.calls, usage.input_tokens, usage.output_tokens) == (2, 110, 25)
        assert float(usage.cost) == 0.36

    async def test_task_llm_usage_leaves_out_other_tasks_and_older_requests(self):
        r = uuid.uuid4()
        self.insert(
            [
                llm_event('INPUT_TOKEN_PROCESSED', r, value=9, tags=['a2a_task_id=t2']),
                llm_event('INPUT_TOKEN_PROCESSED', r, value=9, project_uuid=PROJECT_B),
                llm_event('INPUT_TOKEN_PROCESSED', r, value=9, timestamp=BEFORE_SINCE),
            ]
        )

        usage = await self.event_dao.get_a2a_task_llm_usage(
            project_uuid=PROJECT_A, task_id='t1', since=SINCE
        )

        assert (usage.calls, usage.input_tokens, usage.output_tokens) == (0, 0, 0)
        assert float(usage.cost) == 0

    async def test_task_llm_calls_list_each_tagged_request_oldest_first(self):
        r1, r2 = uuid.uuid4(), uuid.uuid4()
        self.insert(
            [
                llm_event('MODEL_INVOCATION', r2, timestamp=_at(5), model_id='m-b'),
                llm_event('INPUT_TOKEN_PROCESSED', r2, value=7, timestamp=_at(6)),
                llm_event('MODEL_INVOCATION', r1, timestamp=_at(1), model_id='m-a'),
                llm_event('INPUT_TOKEN_PROCESSED', r1, value=100, cost=0.0001),
                llm_event('INPUT_TOKEN_PROCESSED', r1, value=10, cost=0.00002),
                llm_event('OUTPUT_TOKEN_PROCESSED', r1, value=20, cost=0.00005),
            ]
        )

        calls = await self.event_dao.get_a2a_task_llm_calls(
            project_uuid=PROJECT_A, task_id='t1', since=SINCE, limit=3
        )

        assert [
            (c.timestamp, c.request_uuid, c.model, c.input_tokens, c.output_tokens)
            for c in calls
        ] == [(BASE_TIME, r1, 'm-a', 110, 20), (_at(5), r2, 'm-b', 7, 0)]
        assert [float(c.cost) for c in calls] == [0.00017, 0]

    async def test_a_task_llm_call_is_named_after_its_answering_model_not_a_judge(
        self,
    ):
        judged = uuid.uuid4()
        self.insert(
            [
                llm_event(
                    'MODEL_INVOCATION',
                    judged,
                    timestamp=_at(8),
                    model_id='judge',
                    is_judge=True,
                ),
                llm_event('MODEL_INVOCATION', judged, timestamp=_at(7), model_id='m-c'),
            ]
        )

        [call] = await self.event_dao.get_a2a_task_llm_calls(
            project_uuid=PROJECT_A, task_id='t1', since=SINCE, limit=3
        )

        assert call.model == 'm-c'

    async def test_task_llm_calls_stop_at_the_limit(self):
        first, second = uuid.uuid4(), uuid.uuid4()
        self.insert(
            [
                llm_event('MODEL_INVOCATION', first, timestamp=_at(1)),
                llm_event('MODEL_INVOCATION', second, timestamp=_at(2)),
            ]
        )

        calls = await self.event_dao.get_a2a_task_llm_calls(
            project_uuid=PROJECT_A, task_id='t1', since=SINCE, limit=1
        )

        assert [c.request_uuid for c in calls] == [first]

    async def test_task_llm_calls_are_only_the_tasks_requests_with_an_invocation(
        self,
    ):
        self.insert(
            [
                llm_event('CACHE_HIT', uuid.uuid4()),
                llm_event('MODEL_INVOCATION', uuid.uuid4(), tags=['a2a_task_id=t2']),
                llm_event('MODEL_INVOCATION', uuid.uuid4(), project_uuid=PROJECT_B),
                llm_event('MODEL_INVOCATION', uuid.uuid4(), timestamp=BEFORE_SINCE),
            ]
        )

        assert (
            await self.event_dao.get_a2a_task_llm_calls(
                project_uuid=PROJECT_A, task_id='t1', since=SINCE, limit=3
            )
            == []
        )
