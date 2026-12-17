"""Ranked A2A key usage over the `event` table, against a real ClickHouse."""

import datetime as dt
from typing import TypedDict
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


class _Caller(TypedDict, total=False):
    api_key_uuid: uuid.UUID
    api_key_name: str
    group_uuid: uuid.UUID
    group_name: str


KEY_2_CALLER: _Caller = {
    'api_key_uuid': KEY_2,
    'api_key_name': 'key-two',
    'group_uuid': GROUP_2,
    'group_name': 'group-two',
}


def a2a_event(
    project_uuid: uuid.UUID = PROJECT_A,
    api_key_uuid: uuid.UUID = KEY_1,
    api_key_name: str = 'key-one',
    group_uuid: uuid.UUID = GROUP_1,
    group_name: str = 'group-one',
    route_name: str = 'agents',
    timestamp: dt.datetime = BASE_TIME,
    tags: list[str] | None = None,
    event_type: str = 'A2A_INVOCATION',
    a2a_denied: str = '',
):
    return db_mock.get_sample_event(
        event_type=event_type,
        project_uuid=project_uuid,
        api_key_uuid=api_key_uuid,
        api_key_name=api_key_name,
        group_uuid=group_uuid,
        group_name=group_name,
        route_name=route_name,
        timestamp=timestamp,
        tags=tags,
        a2a_method='SendMessage',
        a2a_agent='indexer',
        a2a_denied=a2a_denied,
    )


class EventDAOA2aKeyUsageTest(DatabaseIntegrationClickhouse):
    @override
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.event_dao = EventDAO(cls.db)

    async def usage(
        self,
        route_names: list[str] | None = None,
        _from: dt.datetime | None = None,
        _to: dt.datetime | None = None,
        tags: list[str] | None = None,
        page: int = 1,
        size: int = 50,
    ):
        res = await self.event_dao.get_a2a_key_usage_paginated(
            project_uuid=PROJECT_A,
            route_names=route_names,
            _from=_from,
            _to=_to,
            params=Params(page=page, size=size),
            tags=tags,
        )
        return res.total, [
            (row.key_uuid, row.key_name, row.group_name, row.counter, row.denied)
            for row in res.items
        ]

    async def test_keys_are_ranked_and_their_refusals_counted(self):
        self.insert(
            [
                a2a_event(),
                a2a_event(a2a_denied='hop_limit'),
                a2a_event(a2a_denied='hop_limit'),
                a2a_event(**KEY_2_CALLER, a2a_denied='invalid'),
            ]
        )

        assert await self.usage() == (
            2,
            [
                (KEY_1, 'key-one', 'group-one', 3, 2),
                (KEY_2, 'key-two', 'group-two', 1, 1),
            ],
        )

    async def test_only_the_projects_a2a_invocations_count(self):
        self.insert(
            [
                a2a_event(),
                a2a_event(**KEY_2_CALLER, event_type='MCP_INVOCATION'),
                a2a_event(**KEY_2_CALLER, event_type='A2A_TASK_STATUS_CHANGE'),
                a2a_event(**KEY_2_CALLER, project_uuid=PROJECT_B),
            ]
        )

        assert await self.usage() == (1, [(KEY_1, 'key-one', 'group-one', 1, 0)])

    async def test_the_route_filter_narrows_the_counts(self):
        self.insert([a2a_event(), a2a_event(route_name='other')])

        assert await self.usage(route_names=['agents']) == (
            1,
            [(KEY_1, 'key-one', 'group-one', 1, 0)],
        )

    async def test_the_window_and_tags_narrow_the_counts(self):
        later = BASE_TIME + dt.timedelta(hours=2)
        self.insert(
            [
                a2a_event(tags=['env=prod']),
                a2a_event(timestamp=later, tags=['env=prod']),
                a2a_event(tags=['env=dev']),
            ]
        )

        assert await self.usage(_from=BASE_TIME, _to=BASE_TIME, tags=['env=prod']) == (
            1,
            [(KEY_1, 'key-one', 'group-one', 1, 0)],
        )

    async def test_a_page_holds_the_keys_after_the_previous_ones(self):
        self.insert([a2a_event(), a2a_event(), a2a_event(**KEY_2_CALLER)])

        assert await self.usage(page=2, size=1) == (
            2,
            [(KEY_2, 'key-two', 'group-two', 1, 0)],
        )

    async def test_last_call_is_the_latest_invocation(self):
        later = BASE_TIME + dt.timedelta(minutes=5)
        self.insert([a2a_event(), a2a_event(timestamp=later)])

        res = await self.event_dao.get_a2a_key_usage_paginated(
            project_uuid=PROJECT_A,
            route_names=None,
            _from=None,
            _to=None,
            params=Params(page=1, size=50),
        )

        assert res.items[0].last_call.replace(tzinfo=dt.timezone.utc) == later
