from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi_pagination import Page, Params
from fastapi_pagination.ext.sqlalchemy import apaginate
from sqlalchemy import Row, String, desc, func as F, select
from sqlalchemy.sql import ColumnElement

from radicalbit_ai_gateway.db.clickhouse_database import ClickHouseDatabase
from radicalbit_ai_gateway.db.dao.tags_filter import add_tags_filter
from radicalbit_ai_gateway.db.dao.time_window import add_time_window
from radicalbit_ai_gateway.db.models.event import InvocationChartDataPoint
from radicalbit_ai_gateway.db.tables.event_table import Event
from radicalbit_ai_gateway.models.event_type import EventType
from radicalbit_ai_gateway.utils.chart_utils import (
    get_bucket_function,
    with_timezone_offset,
)

A2aEntityColumn = Literal['A2A_AGENT', 'GROUP_UUID', 'API_KEY_UUID']
# A column a chart series can be keyed by: an entity, or the JSON-RPC method
# of the calls inside one agent.
A2aSeriesColumn = Literal['A2A_AGENT', 'GROUP_UUID', 'API_KEY_UUID', 'A2A_METHOD']

# The event column each A2A chart grouping reads its entity from.
A2A_ENTITY_COLUMNS: dict[str, A2aEntityColumn] = {
    'agents': 'A2A_AGENT',
    'groups': 'GROUP_UUID',
    'keys': 'API_KEY_UUID',
}


class A2aEventDAO:
    """A2A views over the ``event`` table: invocations, task state changes and
    the LLM requests tagged with a task.
    """

    def __init__(self, database: ClickHouseDatabase):
        self.db = database
        self.T = Event.__table__

    def _invocation_conditions(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        _from: datetime | None,
        _to: datetime | None,
        tags: list[str] | None,
    ) -> list[ColumnElement[Any]]:
        """Build the predicate every A2A usage read shares, so the chart and
        the ranked table always start from the same rows.
        """
        T = self.T
        conditions: list[ColumnElement[Any]] = [
            T.c['EVENT_TYPE'] == EventType.A2A_INVOCATION.value,
            T.c['PROJECT_UUID'] == str(project_uuid),
        ]
        add_tags_filter(conditions, T.c['TAGS'], tags=tags)
        if route_names is not None:
            conditions.append(T.c['ROUTE_NAME'].in_(route_names))
        add_time_window(conditions, T.c, _from, _to)
        return conditions

    async def get_key_usage_paginated(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        _from: datetime | None,
        _to: datetime | None,
        params: Params,
        tags: list[str] | None = None,
    ) -> Page[Row[*tuple[Any, ...]]]:
        """Rank the keys that made A2A invocations, refusals included."""
        T = self.T
        conditions = self._invocation_conditions(
            project_uuid, route_names, _from, _to, tags
        )
        stmt = (
            select(
                T.c['API_KEY_UUID'].label('key_uuid'),
                T.c['API_KEY_NAME'].label('key_name'),
                T.c['GROUP_UUID'].label('group_uuid'),
                T.c['GROUP_NAME'].label('group_name'),
                F.count().label('counter'),
                F.countIf(T.c['A2A_DENIED'] != '').label('denied'),
                F.max(T.c['TIMESTAMP']).label('last_call'),
            )
            .select_from(Event)
            .where(*conditions)
            .group_by(
                T.c['API_KEY_UUID'],
                T.c['API_KEY_NAME'],
                T.c['GROUP_UUID'],
                T.c['GROUP_NAME'],
            )
            # A total order, so a key never shows up on two pages
            .order_by(
                desc('counter'),
                desc('last_call'),
                F.toString(T.c['API_KEY_UUID']),
            )
        )
        async with self.db.begin_session() as session:
            return await apaginate(session, stmt, params, unique=False)

    def _entity_column(self, column: A2aSeriesColumn) -> ColumnElement[Any]:
        """Read a column as text; uuids are cast so a caller can pass back
        the uuid the grouped chart gave it.
        """
        if column in ('A2A_AGENT', 'A2A_METHOD'):
            return self.T.c[column]
        return F.cast(self.T.c[column], String)

    async def get_chart_data(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        _from: datetime | None,
        _to: datetime | None,
        granularity: Literal['hours', 'days', 'weeks', 'months'],
        timezone_offset_seconds: int = 0,
        tags: list[str] | None = None,
        series_column: A2aSeriesColumn = 'A2A_AGENT',
        entity: tuple[A2aEntityColumn, str] | None = None,
    ) -> list[InvocationChartDataPoint]:
        """Count A2A invocations per bucket and ``series_column`` value,
        optionally only those of one ``entity`` (column, value).
        """
        T = self.T
        conditions = self._invocation_conditions(
            project_uuid, route_names, _from, _to, tags
        )
        if entity is not None:
            conditions.append(self._entity_column(entity[0]) == entity[1])
        series_expr = self._entity_column(series_column)
        bucket_expr = with_timezone_offset(
            get_bucket_function(granularity), timezone_offset_seconds, T.c['TIMESTAMP']
        )
        stmt = (
            select(
                bucket_expr.label('bucket'),
                series_expr.label('group_by_value'),
                F.count().label('value'),
            )
            .select_from(Event)
            .where(*conditions)
            .group_by('bucket', series_expr)
            .order_by('bucket', 'group_by_value')
        )
        async with self.db.begin_session() as session:
            return [
                InvocationChartDataPoint(bucket=bucket, group_by_value=value, value=n)
                for bucket, value, n in (await session.execute(stmt)).all()
            ]

    async def get_task_events(
        self,
        project_uuid: UUID,
        route_name: str,
        agent_alias: str,
        task_id: str,
        since: datetime,
    ) -> list[Row[*tuple[Any, ...]]]:
        """List the A2A invocations that named a task, refusals included,
        oldest first.
        """
        T = self.T
        conditions = self._task_conditions(
            EventType.A2A_INVOCATION, project_uuid, route_name, agent_alias, task_id
        )
        add_time_window(conditions, T.c, since, None)
        stmt = (
            select(
                T.c['TIMESTAMP'].label('timestamp'),
                T.c['REQUEST_UUID'].label('request_uuid'),
                T.c['A2A_METHOD'].label('method'),
                T.c['API_KEY_UUID'].label('key_uuid'),
                T.c['API_KEY_NAME'].label('key_name'),
                T.c['GROUP_NAME'].label('group_name'),
                T.c['A2A_STATE'].label('state'),
                T.c['A2A_HOPS'].label('hops'),
                T.c['A2A_DENIED'].label('denied'),
            )
            .select_from(Event)
            .where(*conditions)
            .order_by(T.c['TIMESTAMP'])
        )
        async with self.db.begin_session() as session:
            return list((await session.execute(stmt)).all())

    async def get_task_statuses(
        self,
        project_uuid: UUID,
        route_name: str,
        agent_alias: str,
        task_id: str,
        since: datetime,
    ) -> list[Row[*tuple[Any, ...]]]:
        """List the state changes the gateway observed for a task, oldest
        first: when the task entered each state.
        """
        T = self.T
        conditions = self._task_conditions(
            EventType.A2A_TASK_STATUS, project_uuid, route_name, agent_alias, task_id
        )
        add_time_window(conditions, T.c, since, None)
        stmt = (
            select(
                T.c['TIMESTAMP'].label('timestamp'),
                T.c['A2A_STATE'].label('state'),
            )
            .select_from(Event)
            .where(*conditions)
            .order_by(T.c['TIMESTAMP'])
        )
        async with self.db.begin_session() as session:
            return list((await session.execute(stmt)).all())

    def _task_conditions(
        self,
        event_type: EventType,
        project_uuid: UUID,
        route_name: str,
        agent_alias: str,
        task_id: str,
    ) -> list[ColumnElement[Any]]:
        """Select a task's events of ``event_type``."""
        T = self.T
        return [
            T.c['EVENT_TYPE'] == event_type.value,
            T.c['PROJECT_UUID'] == str(project_uuid),
            T.c['ROUTE_NAME'] == route_name,
            T.c['A2A_AGENT'] == agent_alias,
            T.c['A2A_TASK_ID'] == task_id,
        ]

    async def get_refused_calls_paginated(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        agent_alias: str | None,
        params: Params,
    ) -> Page[Row[*tuple[Any, ...]]]:
        """List the A2A invocations the gateway refused that named no task,
        newest first.

        Such a call would have started a task (a SendMessage without a task
        id, say), so no task's timeline shows it.
        """
        T = self.T
        conditions: list[ColumnElement[Any]] = [
            T.c['EVENT_TYPE'] == EventType.A2A_INVOCATION.value,
            T.c['PROJECT_UUID'] == str(project_uuid),
            T.c['A2A_DENIED'] != '',
            T.c['A2A_TASK_ID'] == '',
        ]
        if route_names is not None:
            conditions.append(T.c['ROUTE_NAME'].in_(route_names))
        if agent_alias is not None:
            conditions.append(T.c['A2A_AGENT'] == agent_alias)
        stmt = (
            select(
                T.c['TIMESTAMP'].label('timestamp'),
                T.c['REQUEST_UUID'].label('request_uuid'),
                T.c['ROUTE_NAME'].label('route_name'),
                T.c['A2A_AGENT'].label('agent_alias'),
                T.c['A2A_METHOD'].label('method'),
                T.c['A2A_HOPS'].label('hops'),
                T.c['A2A_DENIED'].label('denied'),
                T.c['API_KEY_UUID'].label('key_uuid'),
                T.c['API_KEY_NAME'].label('key_name'),
                T.c['GROUP_UUID'].label('group_uuid'),
                T.c['GROUP_NAME'].label('group_name'),
            )
            .select_from(Event)
            .where(*conditions)
            # A total order, so a call never shows up on two pages
            .order_by(T.c['TIMESTAMP'].desc(), T.c['REQUEST_UUID'].desc())
        )
        async with self.db.begin_session() as session:
            return await apaginate(session, stmt, params, unique=False)

    async def get_task_llm_usage(
        self, project_uuid: UUID, task_id: str, since: datetime
    ) -> Row[*tuple[Any, ...]]:
        """Aggregate the LLM requests tagged ``a2a_task_id=<task_id>``.

        The gateway copies a request's ``X-RB-Tags`` onto every event it
        emits, so the tag sits on the model invocations and token events of
        those requests. Calls are distinct requests with a model invocation;
        tokens and cost are summed over the processed-token events, as the
        request detail does.
        """
        T = self.T
        event_type = T.c['EVENT_TYPE']
        conditions: list[ColumnElement[Any]] = [
            T.c['PROJECT_UUID'] == str(project_uuid),
            F.has(T.c['TAGS'], f'a2a_task_id={task_id}'),
        ]
        add_time_window(conditions, T.c, since, None)
        input_tokens = event_type == EventType.INPUT_TOKEN_PROCESSED.value
        output_tokens = event_type == EventType.OUTPUT_TOKEN_PROCESSED.value
        stmt = (
            select(
                F.uniqExactIf(
                    T.c['REQUEST_UUID'],
                    event_type == EventType.MODEL_INVOCATION.value,
                ).label('calls'),
                F.sumIf(T.c['VALUE'], input_tokens).label('input_tokens'),
                F.sumIf(T.c['VALUE'], output_tokens).label('output_tokens'),
                F.sumIf(T.c['COST'], input_tokens | output_tokens).label('cost'),
            )
            .select_from(Event)
            .where(*conditions)
        )
        async with self.db.begin_session() as session:
            return (await session.execute(stmt)).one()
