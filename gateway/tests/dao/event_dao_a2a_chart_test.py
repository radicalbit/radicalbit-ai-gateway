"""Bucketed A2A invocations over the `event` table, against a real ClickHouse."""

import datetime as dt
from typing import Literal
import uuid

from typing_extensions import override

from tests.common import db_mock
from tests.common.db_integration_ch import DatabaseIntegrationClickhouse

from radicalbit_ai_gateway.db.dao.event_dao import (
    A2aEntityColumn,
    A2aSeriesColumn,
    EventDAO,
)

PROJECT_A = uuid.UUID('11111111-1111-1111-1111-111111111111')
PROJECT_B = uuid.UUID('22222222-2222-2222-2222-222222222222')

KEY_1 = uuid.UUID(int=1)
KEY_2 = uuid.UUID(int=2)
GROUP_1 = uuid.UUID(int=101)
GROUP_2 = uuid.UUID(int=102)

BASE_TIME = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)


def ts(moment: dt.datetime) -> int:
    return int(moment.timestamp())


H0 = ts(BASE_TIME)
H1 = ts(BASE_TIME + dt.timedelta(hours=1))


def a2a_event(
    project_uuid: uuid.UUID = PROJECT_A,
    api_key_uuid: uuid.UUID = KEY_1,
    group_uuid: uuid.UUID = GROUP_1,
    route_name: str = 'agents',
    timestamp: dt.datetime = BASE_TIME,
    tags: list[str] | None = None,
    event_type: str = 'A2A_INVOCATION',
    a2a_method: str = 'SendMessage',
    a2a_agent: str = 'indexer',
    a2a_denied: str = '',
):
    return db_mock.get_sample_event(
        event_type=event_type,
        project_uuid=project_uuid,
        api_key_uuid=api_key_uuid,
        api_key_name='key-one',
        group_uuid=group_uuid,
        group_name='group-one',
        route_name=route_name,
        timestamp=timestamp,
        tags=tags,
        a2a_method=a2a_method,
        a2a_agent=a2a_agent,
        a2a_denied=a2a_denied,
    )


def buckets(points) -> list[tuple[int, str, int]]:
    return [(p.timestamp, p.group_by_value, p.value) for p in points]


class EventDAOA2aAgentChartTest(DatabaseIntegrationClickhouse):
    @override
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.event_dao = EventDAO(cls.db)

    async def grouped(
        self,
        group_by: Literal['agents', 'groups', 'keys'] = 'agents',
        route_names: list[str] | None = None,
        tags: list[str] | None = None,
    ) -> list[tuple[int, str, int]]:
        return buckets(
            await self.event_dao.get_a2a_agent_chart_data(
                project_uuid=PROJECT_A,
                route_names=route_names,
                _from=None,
                _to=None,
                granularity='hours',
                group_by=group_by,
                tags=tags,
            )
        )

    async def drilled(
        self,
        entity_column: A2aEntityColumn,
        entity_value: str,
        series_column: A2aSeriesColumn | None = None,
    ) -> list[tuple[int, str, int]]:
        return buckets(
            await self.event_dao.get_a2a_agent_chart_data_by_entity(
                project_uuid=PROJECT_A,
                entity_column=entity_column,
                entity_value=entity_value,
                route_names=None,
                _from=None,
                _to=None,
                granularity='hours',
                series_column=series_column,
            )
        )

    async def test_invocations_are_bucketed_per_agent_refusals_included(self):
        self.insert(
            [
                a2a_event(),
                a2a_event(a2a_denied='hop_limit'),
                a2a_event(timestamp=BASE_TIME + dt.timedelta(hours=1), a2a_agent='pdf'),
            ]
        )

        assert await self.grouped() == [(H0, 'indexer', 2), (H1, 'pdf', 1)]

    async def test_only_the_projects_a2a_invocations_count(self):
        self.insert(
            [
                a2a_event(),
                a2a_event(event_type='MCP_INVOCATION'),
                a2a_event(event_type='A2A_TASK_STATUS_CHANGE'),
                a2a_event(project_uuid=PROJECT_B),
            ]
        )

        assert await self.grouped() == [(H0, 'indexer', 1)]

    async def test_routes_and_tags_narrow_the_buckets(self):
        self.insert(
            [
                a2a_event(tags=['env=prod']),
                a2a_event(route_name='other', tags=['env=prod']),
                a2a_event(tags=['env=dev']),
            ]
        )

        assert await self.grouped(route_names=['agents'], tags=['env=prod']) == [
            (H0, 'indexer', 1)
        ]

    async def test_grouped_by_keys_the_series_are_the_key_uuids(self):
        self.insert([a2a_event(), a2a_event(api_key_uuid=KEY_2)])

        assert await self.grouped(group_by='keys') == [
            (H0, str(KEY_1), 1),
            (H0, str(KEY_2), 1),
        ]

    async def test_an_agent_drilled_into_splits_by_method(self):
        self.insert(
            [
                a2a_event(),
                a2a_event(),
                a2a_event(a2a_method='GetTask'),
                a2a_event(a2a_agent='pdf'),
            ]
        )

        assert await self.drilled('A2A_AGENT', 'indexer', 'A2A_METHOD') == [
            (H0, 'GetTask', 1),
            (H0, 'SendMessage', 2),
        ]

    async def test_a_group_drilled_into_is_its_own_series(self):
        self.insert([a2a_event(), a2a_event(group_uuid=GROUP_2)])

        assert await self.drilled('GROUP_UUID', str(GROUP_2)) == [(H0, str(GROUP_2), 1)]
