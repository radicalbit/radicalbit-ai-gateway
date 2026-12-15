import contextlib
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi_pagination import Page, Params

from radicalbit_ai_gateway.db.dao.event_dao import A2A_ENTITY_COLUMNS, EventDAO
from radicalbit_ai_gateway.db.models.event import InvocationChartDataPoint
from radicalbit_ai_gateway.models.a2a_usage_dto import (
    A2aAgentChartDataDTO,
    A2aAgentChartDataSeriesDTO,
    A2aKeyUsageDTO,
)
from radicalbit_ai_gateway.services.group_service import GroupService
from radicalbit_ai_gateway.services.key_service import KeyService
from radicalbit_ai_gateway.utils.chart_utils import (
    determine_granularity,
    generate_chart_timestamps,
    prepare_chart_time_range,
)


class A2aUsageService:
    """A2A usage views on the Usage page, read from A2A invocation events."""

    def __init__(
        self,
        event_dao: EventDAO,
        key_service: KeyService,
        group_service: GroupService,
    ):
        self.event_dao = event_dao
        self.key_service = key_service
        self.group_service = group_service

    async def get_a2a_key_usage(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        _from: datetime | None,
        _to: datetime | None,
        params: Params,
        tags: list[str] | None = None,
    ) -> Page[A2aKeyUsageDTO]:
        page = await self.event_dao.get_a2a_key_usage_paginated(
            project_uuid=project_uuid,
            route_names=route_names,
            _from=_from,
            _to=_to,
            params=params,
            tags=tags,
        )
        items = [
            A2aKeyUsageDTO(
                key_uuid=row.key_uuid,
                key_name=row.key_name,
                group_uuid=row.group_uuid,
                group_name=row.group_name,
                counter=row.counter,
                denied=row.denied,
                last_call=int(row.last_call.timestamp()),
            )
            for row in page.items
        ]
        return Page[A2aKeyUsageDTO].create(items, params, total=page.total)

    async def get_a2a_agent_chart_data(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        _from: datetime | None,
        _to: datetime | None,
        group_by: Literal['agents', 'groups', 'keys'] = 'agents',
        tags: list[str] | None = None,
    ) -> A2aAgentChartDataDTO:
        """A2A invocations over time, one series per entity in the grouping."""
        _from_utc, _to_utc, timezone_offset_seconds = prepare_chart_time_range(
            _from, _to
        )
        granularity = determine_granularity(_from, _to)
        chart_data_points = await self.event_dao.get_a2a_agent_chart_data(
            project_uuid=project_uuid,
            route_names=route_names,
            _from=_from_utc,
            _to=_to_utc,
            granularity=granularity,
            group_by=group_by,
            timezone_offset_seconds=timezone_offset_seconds,
            tags=tags,
        )
        return await self._build_chart(
            chart_data_points,
            group_by=group_by,
            granularity=granularity,
            _from_utc=_from_utc,
            _to_utc=_to_utc,
            timezone_offset_seconds=timezone_offset_seconds,
        )

    async def get_a2a_agent_chart_data_by_entity(
        self,
        project_uuid: UUID,
        group_by: Literal['agents', 'groups', 'keys'],
        entity_value: str,
        route_names: list[str] | None,
        _from: datetime | None,
        _to: datetime | None,
        tags: list[str] | None = None,
    ) -> A2aAgentChartDataDTO:
        """One entity's A2A invocations over time.

        A group or key is one series, the entity itself. An agent alias
        splits into one series per JSON-RPC method of its calls.
        """
        _from_utc, _to_utc, timezone_offset_seconds = prepare_chart_time_range(
            _from, _to
        )
        granularity = determine_granularity(_from, _to)
        chart_data_points = await self.event_dao.get_a2a_agent_chart_data_by_entity(
            project_uuid=project_uuid,
            entity_column=A2A_ENTITY_COLUMNS[group_by],
            entity_value=entity_value,
            route_names=route_names,
            _from=_from_utc,
            _to=_to_utc,
            granularity=granularity,
            timezone_offset_seconds=timezone_offset_seconds,
            tags=tags,
            series_column='A2A_METHOD' if group_by == 'agents' else None,
        )
        return await self._build_chart(
            chart_data_points,
            group_by=group_by,
            granularity=granularity,
            _from_utc=_from_utc,
            _to_utc=_to_utc,
            timezone_offset_seconds=timezone_offset_seconds,
        )

    async def _build_chart(
        self,
        chart_data_points: list[InvocationChartDataPoint],
        group_by: Literal['agents', 'groups', 'keys'],
        granularity: Literal['hours', 'days', 'weeks', 'months'],
        _from_utc: datetime | None,
        _to_utc: datetime | None,
        timezone_offset_seconds: int,
    ) -> A2aAgentChartDataDTO:
        """Turn sparse bucket rows into zero-filled series on a shared axis."""
        if not chart_data_points:
            return A2aAgentChartDataDTO(
                granularity=granularity,
                timestamp=[],
                data=[],
                total=0,
            )

        _to_utc = _to_utc or datetime.now(timezone.utc)
        _from_utc = _from_utc or datetime.fromtimestamp(
            chart_data_points[0].timestamp, timezone.utc
        )
        all_timestamps = generate_chart_timestamps(
            _from_utc, _to_utc, granularity, timezone_offset_seconds
        )

        # Keyed by the raw grouping value, never by the display name: two
        # groups can carry the same name.
        series_data: dict[str, dict[int, int]] = {}
        for point in chart_data_points:
            series_data.setdefault(point.group_by_value, {})[point.timestamp] = (
                point.value
            )

        names = await self._resolve_names(list(series_data), group_by)

        series_list = sorted(
            (
                A2aAgentChartDataSeriesDTO(
                    name=names[value][0],
                    uuid=names[value][1],
                    data=[series_data[value].get(ts, 0) for ts in all_timestamps],
                )
                for value in series_data
            ),
            key=lambda series: (series.name, str(series.uuid or '')),
        )

        return A2aAgentChartDataDTO(
            granularity=granularity,
            timestamp=all_timestamps,
            data=series_list,
            total=sum(point.value for point in chart_data_points),
        )

    async def _resolve_names(
        self,
        group_by_values: list[str],
        group_by: Literal['agents', 'groups', 'keys'],
    ) -> dict[str, tuple[str, UUID | None]]:
        """Map each raw grouping value to its display name and uuid.

        An agent alias, or a method inside one agent, is its own name.
        """
        if group_by == 'agents':
            return {value: (value, None) for value in group_by_values}

        uuid_str_to_obj: dict[str, UUID] = {}
        for value in group_by_values:
            with contextlib.suppress(ValueError):
                uuid_str_to_obj[value] = UUID(value)
        unique_ids = list(uuid_str_to_obj.values())
        names_map = (
            await self.key_service.get_names_by_uuids(unique_ids)
            if group_by == 'keys'
            else await self.group_service.get_names_by_uuids(unique_ids)
        )
        entity_label = 'Key' if group_by == 'keys' else 'Group'

        resolved: dict[str, tuple[str, UUID | None]] = {}
        for value in group_by_values:
            uuid_obj = uuid_str_to_obj.get(value)
            if uuid_obj is None:
                resolved[value] = (value, None)
                continue
            resolved[value] = (
                names_map.get(uuid_obj, f'Deleted {entity_label} ({value[:8]})'),
                uuid_obj,
            )
        return resolved
