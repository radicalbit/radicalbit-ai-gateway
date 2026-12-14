import asyncio
import contextlib
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from uuid import UUID

from fastapi_pagination import Page, Params

from radicalbit_ai_gateway.db.dao.a2a_event_dao import A2A_ENTITY_COLUMNS, A2aEventDAO
from radicalbit_ai_gateway.db.dao.a2a_task_dao import A2aTaskDAO
from radicalbit_ai_gateway.db.tables.a2a_task_table import A2aTask
from radicalbit_ai_gateway.models.a2a_admin_dto import (
    A2aAgentCardDTO,
    A2aAgentDTO,
    A2aKeyUsageDTO,
    A2aRefusedCallDTO,
    A2aRouteAgentsDTO,
    A2aSkillDTO,
    A2aTaskDetailDTO,
    A2aTaskDTO,
    A2aTaskEventDTO,
    A2aTaskJourneyDTO,
    A2aTaskLlmUsageDTO,
    A2aTaskStateDTO,
)
from radicalbit_ai_gateway.models.a2a_agent import A2aAgent
from radicalbit_ai_gateway.models.a2a_task import INPUT_WAIT_STATES
from radicalbit_ai_gateway.models.gateway_config import GatewayConfig
from radicalbit_ai_gateway.models.mcp_usage_dto import (
    McpServerChartDataDTO,
    McpServerChartDataSeriesDTO,
)
from radicalbit_ai_gateway.services.a2a_catalog_service import (
    A2aAgentUnreachableError,
    A2aCatalogService,
)
from radicalbit_ai_gateway.services.group_service import GroupService
from radicalbit_ai_gateway.services.key_service import KeyService
from radicalbit_ai_gateway.utils.chart_utils import (
    determine_granularity,
    generate_chart_timestamps,
    prepare_chart_time_range,
)
from radicalbit_ai_gateway.utils.exceptions import GatewayNotFoundError

A2aGroupBy = Literal['agents', 'groups', 'keys']

# How far before a task's creation its events are read: the gateway records a
# task when a response names it, after the work (and the LLM calls) started.
TASK_EVENTS_SLACK = timedelta(days=1)


def _card_dto(card: dict[str, Any]) -> A2aAgentCardDTO:
    capabilities = card.get('capabilities') or {}
    return A2aAgentCardDTO(
        name=card.get('name', ''),
        description=card.get('description', ''),
        version=card.get('version', ''),
        streaming=bool(capabilities.get('streaming', False)),
        push_notifications=bool(capabilities.get('pushNotifications', False)),
        skills=[
            A2aSkillDTO(
                id=skill.get('id', ''),
                name=skill.get('name', ''),
                description=skill.get('description', ''),
                tags=skill.get('tags', []),
            )
            for skill in card.get('skills', [])
        ],
    )


def _task_dto(
    task: A2aTask, key_name: str | None, group_name: str | None
) -> A2aTaskDTO:
    return A2aTaskDTO(
        route_name=task.route_name,
        agent_alias=task.agent_alias,
        task_id=task.task_id,
        context_id=task.context_id,
        state=task.state,
        owner_key_uuid=task.owner_key_uuid,
        owner_key_name=key_name,
        owner_group_uuid=task.owner_group_uuid,
        owner_group_name=group_name,
        hops=task.hops,
        created_at=int(task.created_at.timestamp()),
        updated_at=int(task.updated_at.timestamp()),
    )


def _millis(delta: timedelta) -> int:
    return round(delta.total_seconds() * 1000)


def task_journey(
    statuses: list[tuple[datetime, str]], now: datetime
) -> A2aTaskJourneyDTO:
    """Return a task's journey from the states it entered, ``(entered at,
    state)`` oldest first: each state lasts until the next one, the last one
    is still current.

    The wait for the caller sums the INPUT_REQUIRED and AUTH_REQUIRED states,
    up to ``now`` for a task still waiting.
    """
    states = [
        A2aTaskStateDTO(
            state=state,
            entered_at=entered_at,
            duration_ms=_millis(statuses[i + 1][0] - entered_at)
            if i + 1 < len(statuses)
            else None,
        )
        for i, (entered_at, state) in enumerate(statuses)
    ]
    waits = [s for s in states if s.state in INPUT_WAIT_STATES]
    wait_ms = sum(s.duration_ms for s in waits if s.duration_ms is not None)
    ongoing = bool(states) and states[-1].state in INPUT_WAIT_STATES
    if ongoing:
        wait_ms += _millis(now - states[-1].entered_at)
    return A2aTaskJourneyDTO(
        states=states, input_wait_ms=wait_ms, input_wait_ongoing=ongoing
    )


class A2aAdminService:
    """The A2A views of the management API: agents, tasks and usage."""

    def __init__(
        self,
        task_dao: A2aTaskDAO,
        event_dao: A2aEventDAO,
        catalog: A2aCatalogService,
        key_service: KeyService,
        group_service: GroupService,
    ):
        self.task_dao = task_dao
        self.event_dao = event_dao
        self.catalog = catalog
        self.key_service = key_service
        self.group_service = group_service

    async def get_agents(
        self, base_url: str, project_name: str, config: GatewayConfig
    ) -> list[A2aRouteAgentsDTO]:
        """List the agents of every route that exposes some, with their cards.

        An agent whose card can't be read is listed as unreachable.
        """
        routes = {
            route_name: config.get_route_a2a_agents(route_name)
            for route_name in config.routes
        }
        pairs = [(route, agent) for route, agents in routes.items() for agent in agents]
        cards = await asyncio.gather(
            *(
                self.catalog.card(base_url, project_name, route, agent)
                for route, agent in pairs
            ),
            return_exceptions=True,
        )
        out: dict[str, list[A2aAgentDTO]] = {}
        for (route, agent), card in zip(pairs, cards, strict=True):
            if isinstance(card, BaseException) and not isinstance(
                card, A2aAgentUnreachableError
            ):
                raise card
            out.setdefault(route, []).append(self._agent_dto(agent, card))
        return [
            A2aRouteAgentsDTO(route_name=route, agents=agents)
            for route, agents in out.items()
        ]

    @staticmethod
    def _agent_dto(
        agent: A2aAgent, card: dict[str, Any] | BaseException
    ) -> A2aAgentDTO:
        if isinstance(card, BaseException):
            return A2aAgentDTO(
                alias=agent.alias, url=agent.url, reachable=False, card=None
            )
        return A2aAgentDTO(
            alias=agent.alias, url=agent.url, reachable=True, card=_card_dto(card)
        )

    async def get_tasks(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        agent_alias: str | None,
        state: str | None,
        params: Params,
    ) -> Page[A2aTaskDTO]:
        page = await self.task_dao.list_paginated(
            project_uuid, route_names, agent_alias, state, params
        )
        items = [_task_dto(*row) for row in page.items]
        return Page[A2aTaskDTO].create(items, params, total=page.total)

    async def get_refused_calls(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        agent_alias: str | None,
        params: Params,
    ) -> Page[A2aRefusedCallDTO]:
        page = await self.event_dao.get_refused_calls_paginated(
            project_uuid, route_names, agent_alias, params
        )
        items = [A2aRefusedCallDTO.model_validate(row._asdict()) for row in page.items]
        return Page[A2aRefusedCallDTO].create(items, params, total=page.total)

    async def get_task_detail(
        self, project_uuid: UUID, route_name: str, agent_alias: str, task_id: str
    ) -> A2aTaskDetailDTO:
        """Return a task, the A2A invocations that named it, the states it went
        through and the LLM usage tagged with it.
        """
        row = await self.task_dao.get_with_owner_names(
            project_uuid, route_name, agent_alias, task_id
        )
        if row is None:
            raise GatewayNotFoundError(
                f"A2A task '{task_id}' of '{route_name}/{agent_alias}' not found"
            )
        task = _task_dto(*row)
        since = row[0].created_at - TASK_EVENTS_SLACK
        events = await self.event_dao.get_task_events(
            project_uuid, route_name, agent_alias, task_id, since
        )
        statuses = await self.event_dao.get_task_statuses(
            project_uuid, route_name, agent_alias, task_id, since
        )
        llm = await self.event_dao.get_task_llm_usage(project_uuid, task_id, since)
        return A2aTaskDetailDTO(
            task=task,
            events=[A2aTaskEventDTO.model_validate(e._asdict()) for e in events],
            journey=task_journey(
                [(s.timestamp, s.state) for s in statuses], datetime.now(timezone.utc)
            ),
            llm=A2aTaskLlmUsageDTO(
                calls=llm.calls,
                input_tokens=int(llm.input_tokens),
                output_tokens=int(llm.output_tokens),
                cost=float(llm.cost),
            ),
        )

    async def get_key_usage(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        _from: datetime | None,
        _to: datetime | None,
        params: Params,
        tags: list[str] | None = None,
    ) -> Page[A2aKeyUsageDTO]:
        page = await self.event_dao.get_key_usage_paginated(
            project_uuid, route_names, _from, _to, params, tags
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

    async def get_chart_data(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        _from: datetime | None,
        _to: datetime | None,
        group_by: A2aGroupBy = 'agents',
        entity_value: str | None = None,
        tags: list[str] | None = None,
    ) -> McpServerChartDataDTO:
        """A2A invocations over time, in the MCP servers chart's shape.

        Without ``entity_value``: one series per entity of ``group_by``.
        With it: only that entity's invocations, one series for a group or
        key, one per JSON-RPC method for an agent.
        """
        _from_utc, _to_utc, offset = prepare_chart_time_range(_from, _to)
        granularity = determine_granularity(_from, _to)
        entity_column = A2A_ENTITY_COLUMNS[group_by]
        points = await self.event_dao.get_chart_data(
            project_uuid=project_uuid,
            route_names=route_names,
            _from=_from_utc,
            _to=_to_utc,
            granularity=granularity,
            timezone_offset_seconds=offset,
            tags=tags,
            series_column='A2A_METHOD'
            if entity_value is not None and group_by == 'agents'
            else entity_column,
            entity=(entity_column, entity_value) if entity_value is not None else None,
        )
        if not points:
            return McpServerChartDataDTO(
                granularity=granularity, timestamp=[], data=[], total=0
            )

        axis = generate_chart_timestamps(
            _from_utc or datetime.fromtimestamp(points[0].timestamp, timezone.utc),
            _to_utc or datetime.now(timezone.utc),
            granularity,
            offset,
        )
        # Keyed by the raw value, never the name: two groups can share one
        series: dict[str, dict[int, int]] = {}
        for point in points:
            series.setdefault(point.group_by_value, {})[point.timestamp] = point.value
        names = await self._resolve_names(list(series), group_by)
        return McpServerChartDataDTO(
            granularity=granularity,
            timestamp=axis,
            data=sorted(
                (
                    McpServerChartDataSeriesDTO(
                        name=names[value][0],
                        uuid=names[value][1],
                        data=[counts.get(ts, 0) for ts in axis],
                    )
                    for value, counts in series.items()
                ),
                key=lambda s: (s.name, str(s.uuid or '')),
            ),
            total=sum(point.value for point in points),
        )

    async def _resolve_names(
        self, values: list[str], group_by: A2aGroupBy
    ) -> dict[str, tuple[str, UUID | None]]:
        """Map each series value to its display name and uuid. An agent alias
        or a method is its own name.
        """
        if group_by == 'agents':
            return {value: (value, None) for value in values}
        uuids: dict[str, UUID] = {}
        for value in values:
            with contextlib.suppress(ValueError):
                uuids[value] = UUID(value)
        names = (
            await self.key_service.get_names_by_uuids(list(uuids.values()))
            if group_by == 'keys'
            else await self.group_service.get_names_by_uuids(list(uuids.values()))
        )
        label = 'Key' if group_by == 'keys' else 'Group'
        return {
            value: (
                (
                    names.get(uuids[value], f'Deleted {label} ({value[:8]})'),
                    uuids[value],
                )
                if value in uuids
                else (value, None)
            )
            for value in values
        }
