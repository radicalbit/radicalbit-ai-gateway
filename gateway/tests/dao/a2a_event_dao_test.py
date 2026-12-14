"""A2A reads over the `event` table, against a real ClickHouse."""

import datetime as dt
from typing import TypedDict
import uuid

from fastapi_pagination import Params
from typing_extensions import override

from tests.common import db_mock
from tests.common.db_integration_ch import DatabaseIntegrationClickhouse

from radicalbit_ai_gateway.db.dao.a2a_event_dao import A2aEventDAO
from radicalbit_ai_gateway.db.tables.event_table import Event

PROJECT_A = uuid.UUID('11111111-1111-1111-1111-111111111111')
PROJECT_B = uuid.UUID('22222222-2222-2222-2222-222222222222')
KEY_1 = uuid.UUID(int=1)
KEY_2 = uuid.UUID(int=2)
GROUP_1 = uuid.UUID(int=101)
GROUP_2 = uuid.UUID(int=102)

BASE_TIME = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
SINCE = BASE_TIME - dt.timedelta(days=1)


class _Caller(TypedDict):
    key: uuid.UUID
    key_name: str
    group: uuid.UUID
    group_name: str


def a2a_event(
    project_uuid: uuid.UUID = PROJECT_A,
    key: uuid.UUID = KEY_1,
    key_name: str = 'key-one',
    group: uuid.UUID = GROUP_1,
    group_name: str = 'group-one',
    route_name: str = 'agents',
    timestamp: dt.datetime = BASE_TIME,
    event_type: str = 'A2A_INVOCATION',
    method: str = 'SendMessage',
    agent: str = 'indexer',
    task_id: str = 't1',
    state: str = '',
    hops: int = 0,
    denied: str = '',
    tags: list[str] | None = None,
) -> Event:
    return Event(
        request_uuid=uuid.uuid4(),
        timestamp=timestamp,
        date=timestamp.date(),
        event_type=event_type,
        route_name=route_name,
        project_uuid=project_uuid,
        api_key_uuid=key,
        api_key_name=key_name,
        group_uuid=group,
        group_name=group_name,
        tags=tags or [],
        attributes={},
        a2a_method=method,
        a2a_agent=agent,
        a2a_task_id=task_id,
        a2a_state=state,
        a2a_hops=hops,
        a2a_denied=denied,
    )


def llm_event(
    event_type: str,
    request_uuid: uuid.UUID,
    value: int = 1,
    cost: float = 0.0,
    tags: list[str] | None = None,
    project_uuid: uuid.UUID = PROJECT_A,
    timestamp: dt.datetime = BASE_TIME,
) -> Event:
    return db_mock.get_sample_event(
        event_type=event_type,
        request_uuid=request_uuid,
        project_uuid=project_uuid,
        value=value,
        cost=cost,
        tags=tags if tags is not None else ['a2a_agent=indexer', 'a2a_task_id=t1'],
        timestamp=timestamp,
    )


class A2aEventDAOTest(DatabaseIntegrationClickhouse):
    @override
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dao = A2aEventDAO(cls.db)

    async def test_key_usage_ranks_keys_and_counts_refusals(self):
        key_2: _Caller = {
            'key': KEY_2,
            'key_name': 'key-two',
            'group': GROUP_2,
            'group_name': 'group-two',
        }
        later = BASE_TIME + dt.timedelta(minutes=5)
        self.insert(
            [
                a2a_event(),
                a2a_event(timestamp=later, denied='hop_limit'),
                a2a_event(**key_2, denied='invalid'),
                a2a_event(**key_2, route_name='other'),
                a2a_event(**key_2, event_type='MCP_INVOCATION'),
                a2a_event(**key_2, project_uuid=PROJECT_B),
            ]
        )

        async def usage(route_names=None, size=50, page=1):
            res = await self.dao.get_key_usage_paginated(
                PROJECT_A, route_names, None, None, Params(page=page, size=size)
            )
            return res.total, [
                (r.key_uuid, r.key_name, r.group_name, r.counter, r.denied)
                for r in res.items
            ]

        k1 = (KEY_1, 'key-one', 'group-one')
        k2 = (KEY_2, 'key-two', 'group-two')
        assert await usage() == (2, [(*k1, 2, 1), (*k2, 2, 1)])
        assert await usage(route_names=['agents']) == (2, [(*k1, 2, 1), (*k2, 1, 1)])
        assert await usage(size=1, page=2) == (2, [(*k2, 2, 1)])

        res = await self.dao.get_key_usage_paginated(
            PROJECT_A, None, None, None, Params(page=1, size=1)
        )
        assert res.items[0].last_call.replace(tzinfo=dt.timezone.utc) == later

    async def test_chart_buckets_per_entity_and_per_method_inside_an_agent(self):
        hour = BASE_TIME + dt.timedelta(hours=1)
        self.insert(
            [
                a2a_event(),
                a2a_event(method='GetTask'),
                a2a_event(timestamp=hour, agent='pdf'),
                a2a_event(key=KEY_2, group=GROUP_2),
                a2a_event(event_type='MCP_INVOCATION'),
            ]
        )

        async def chart(**kwargs):
            points = await self.dao.get_chart_data(
                PROJECT_A, None, None, None, 'hours', **kwargs
            )
            return [(p.bucket.hour, p.group_by_value, p.value) for p in points]

        assert await chart() == [(10, 'indexer', 3), (11, 'pdf', 1)]
        assert await chart(series_column='API_KEY_UUID') == [
            (10, str(KEY_1), 2),
            (10, str(KEY_2), 1),
            (11, str(KEY_1), 1),
        ]
        assert await chart(
            series_column='A2A_METHOD', entity=('A2A_AGENT', 'indexer')
        ) == [(10, 'GetTask', 1), (10, 'SendMessage', 2)]
        assert await chart(
            series_column='GROUP_UUID', entity=('GROUP_UUID', str(GROUP_2))
        ) == [(10, str(GROUP_2), 1)]

    async def test_task_events_are_the_invocations_naming_the_task_oldest_first(self):
        def at(seconds):
            return BASE_TIME + dt.timedelta(seconds=seconds)

        self.insert(
            [
                a2a_event(timestamp=at(2), method='GetTask', state='TASK_STATE_DONE'),
                a2a_event(timestamp=at(0), state='TASK_STATE_WORKING', hops=1),
                a2a_event(timestamp=at(1), key=KEY_2, denied='invalid'),
                a2a_event(task_id='t2'),
                a2a_event(agent='pdf'),
                a2a_event(route_name='other'),
                a2a_event(project_uuid=PROJECT_B),
                a2a_event(timestamp=SINCE - dt.timedelta(days=1)),
            ]
        )
        events = await self.dao.get_task_events(
            PROJECT_A, 'agents', 'indexer', 't1', SINCE
        )
        assert [(e.method, e.key_uuid, e.state, e.hops, e.denied) for e in events] == [
            ('SendMessage', KEY_1, 'TASK_STATE_WORKING', 1, ''),
            ('SendMessage', KEY_2, '', 0, 'invalid'),
            ('GetTask', KEY_1, 'TASK_STATE_DONE', 0, ''),
        ]
        assert (events[0].key_name, events[0].group_name) == ('key-one', 'group-one')

    async def test_task_statuses_are_the_task_state_changes_oldest_first(self):
        def at(seconds):
            return BASE_TIME + dt.timedelta(seconds=seconds)

        def status(**kwargs):
            return a2a_event(event_type='A2A_TASK_STATUS', **kwargs)

        self.insert(
            [
                status(timestamp=at(5), state='TASK_STATE_WORKING'),
                status(timestamp=at(0), state='TASK_STATE_SUBMITTED'),
                status(timestamp=at(2), state='TASK_STATE_INPUT_REQUIRED'),
                # Not a state change: the invocation that observed it
                a2a_event(timestamp=at(1), state='TASK_STATE_INPUT_REQUIRED'),
                status(task_id='t2', state='TASK_STATE_FAILED'),
                status(agent='pdf', state='TASK_STATE_FAILED'),
                status(route_name='other', state='TASK_STATE_FAILED'),
                status(project_uuid=PROJECT_B, state='TASK_STATE_FAILED'),
                status(
                    timestamp=SINCE - dt.timedelta(days=1), state='TASK_STATE_FAILED'
                ),
            ]
        )
        statuses = await self.dao.get_task_statuses(
            PROJECT_A, 'agents', 'indexer', 't1', SINCE
        )
        assert [(s.timestamp, s.state) for s in statuses] == [
            (at(0), 'TASK_STATE_SUBMITTED'),
            (at(2), 'TASK_STATE_INPUT_REQUIRED'),
            (at(5), 'TASK_STATE_WORKING'),
        ]

    async def test_refused_calls_are_the_refusals_naming_no_task_newest_first(self):
        def at(seconds):
            return BASE_TIME + dt.timedelta(seconds=seconds)

        self.insert(
            [
                a2a_event(timestamp=at(0), task_id='', hops=5, denied='hop_limit'),
                a2a_event(
                    timestamp=at(2),
                    task_id='',
                    method='SendStreamingMessage',
                    key=KEY_2,
                    key_name='key-two',
                    group=GROUP_2,
                    group_name='group-two',
                    denied='not_member',
                ),
                a2a_event(timestamp=at(1), task_id='', agent='pdf', denied='invalid'),
                a2a_event(
                    timestamp=at(3), task_id='', route_name='other', denied='invalid'
                ),
                # Refused but naming a task: in that task's timeline
                a2a_event(task_id='t1', denied='hop_limit'),
                # Forwarded, other event type, other project
                a2a_event(task_id=''),
                a2a_event(task_id='', event_type='MCP_INVOCATION', denied='invalid'),
                a2a_event(task_id='', project_uuid=PROJECT_B, denied='invalid'),
            ]
        )

        async def refused(route_names=None, agent=None, size=50, page=1):
            res = await self.dao.get_refused_calls_paginated(
                PROJECT_A, route_names, agent, Params(page=page, size=size)
            )
            return res.total, [
                (r.route_name, r.agent_alias, r.method, r.hops, r.denied, r.key_uuid)
                for r in res.items
            ]

        other = ('other', 'indexer', 'SendMessage', 0, 'invalid', KEY_1)
        member = ('agents', 'indexer', 'SendStreamingMessage', 0, 'not_member', KEY_2)
        pdf = ('agents', 'pdf', 'SendMessage', 0, 'invalid', KEY_1)
        hop = ('agents', 'indexer', 'SendMessage', 5, 'hop_limit', KEY_1)
        assert await refused() == (4, [other, member, pdf, hop])
        assert await refused(route_names=['agents']) == (3, [member, pdf, hop])
        assert await refused(agent='indexer') == (3, [other, member, hop])
        assert await refused(size=2, page=2) == (4, [pdf, hop])

        res = await self.dao.get_refused_calls_paginated(
            PROJECT_A, None, None, Params(page=1, size=50)
        )
        second = res.items[1]
        assert (
            second.key_name,
            second.group_uuid,
            second.group_name,
            second.timestamp.replace(tzinfo=dt.timezone.utc),
        ) == ('key-two', GROUP_2, 'group-two', at(2))
        assert isinstance(second.request_uuid, uuid.UUID)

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
                # Other task, other project, before the window
                llm_event(
                    'INPUT_TOKEN_PROCESSED', r2, value=999, tags=['a2a_task_id=t2']
                ),
                llm_event(
                    'INPUT_TOKEN_PROCESSED', r2, value=999, project_uuid=PROJECT_B
                ),
                llm_event(
                    'INPUT_TOKEN_PROCESSED',
                    r2,
                    value=999,
                    timestamp=SINCE - dt.timedelta(days=1),
                ),
            ]
        )
        usage = await self.dao.get_task_llm_usage(PROJECT_A, 't1', SINCE)
        assert (usage.calls, usage.input_tokens, usage.output_tokens) == (2, 110, 25)
        assert float(usage.cost) == 0.36

        empty = await self.dao.get_task_llm_usage(PROJECT_A, 'missing', SINCE)
        assert (empty.calls, empty.input_tokens, empty.output_tokens) == (0, 0, 0)
        assert float(empty.cost) == 0
