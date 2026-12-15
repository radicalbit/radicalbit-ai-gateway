import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from fastapi_pagination import Page, Params

from radicalbit_ai_gateway.a2a_proxy.errors import A2aUpstreamError
from radicalbit_ai_gateway.a2a_proxy.jsonrpc import SEND_METHODS
from radicalbit_ai_gateway.db.dao.a2a_task_dao import A2aTaskDAO
from radicalbit_ai_gateway.db.dao.event_dao import EventDAO
from radicalbit_ai_gateway.db.dao.request_event_dao import RequestEventDAO
from radicalbit_ai_gateway.db.tables.a2a_task_table import A2aTask
from radicalbit_ai_gateway.models.a2a_agent import A2aAgent
from radicalbit_ai_gateway.models.a2a_task import INPUT_WAIT_STATES
from radicalbit_ai_gateway.models.a2a_task_dto import (
    A2aAgentCardDTO,
    A2aAgentDTO,
    A2aRefusedCallDTO,
    A2aRouteAgentsDTO,
    A2aSkillDTO,
    A2aTaskDetailDTO,
    A2aTaskDTO,
    A2aTaskEventDTO,
    A2aTaskJourneyDTO,
    A2aTaskLlmCallDTO,
    A2aTaskLlmUsageDTO,
    A2aTaskStateDTO,
)
from radicalbit_ai_gateway.models.gateway_config import GatewayConfig
from radicalbit_ai_gateway.services.a2a_catalog_service import A2aCatalogService
from radicalbit_ai_gateway.utils.exceptions import GatewayNotFoundError

# How far before a task's creation its events are read: the gateway records a
# task when a response names it, after the work (and the LLM calls) started.
TASK_EVENTS_SLACK = timedelta(days=1)
# The LLM calls a task detail lists; its totals count them all.
LLM_CALLS_LIMIT = 20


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


def _refused_call_dto(row: Any) -> A2aRefusedCallDTO:
    return A2aRefusedCallDTO(
        timestamp=int(row.timestamp.timestamp()),
        request_uuid=row.request_uuid,
        route_name=row.route_name,
        agent_alias=row.agent_alias,
        method=row.method,
        hops=row.hops,
        denied=row.denied,
        key_uuid=row.key_uuid,
        key_name=row.key_name,
        group_uuid=row.group_uuid,
        group_name=row.group_name,
    )


def _llm_call_dto(row: Any) -> A2aTaskLlmCallDTO:
    return A2aTaskLlmCallDTO(
        timestamp=int(row.timestamp.timestamp()),
        request_uuid=row.request_uuid,
        model=row.model,
        input_tokens=int(row.input_tokens),
        output_tokens=int(row.output_tokens),
        cost=float(row.cost),
    )


def _millis(delta: timedelta) -> int:
    return round(delta.total_seconds() * 1000)


def task_journey(
    statuses: list[tuple[datetime, str, UUID | None]],
    now: datetime,
    call_arrived_at: datetime | None = None,
) -> A2aTaskJourneyDTO:
    """Return a task's journey from the states it entered, ``(entered at,
    state, request uuid)`` oldest first: each state lasts until the next
    one, the last one is still current.

    The wait for the caller sums the INPUT_REQUIRED and AUTH_REQUIRED states,
    up to ``now`` for a task still waiting.

    ``call_arrived_at`` is when the non-streaming call that showed the first
    state reached the gateway, if it was one: the first state is then
    ``observed_after_ms`` that arrival, the agent's states in between unseen.
    """
    states = [
        A2aTaskStateDTO(
            state=state,
            entered_at=entered_at,
            duration_ms=_millis(statuses[i + 1][0] - entered_at)
            if i + 1 < len(statuses)
            else None,
            request_uuid=request_uuid,
        )
        for i, (entered_at, state, request_uuid) in enumerate(statuses)
    ]
    if states and call_arrived_at is not None:
        states[0].observed_after_ms = max(
            0, _millis(states[0].entered_at - call_arrived_at)
        )
    waits = [s for s in states if s.state in INPUT_WAIT_STATES]
    wait_ms = sum(s.duration_ms for s in waits if s.duration_ms is not None)
    ongoing = bool(states) and states[-1].state in INPUT_WAIT_STATES
    if ongoing:
        wait_ms += _millis(now - states[-1].entered_at)
    return A2aTaskJourneyDTO(
        states=states, input_wait_ms=wait_ms, input_wait_ongoing=ongoing
    )


class A2aTaskService:
    """The A2A views of Observability and Routes: agents, tasks and the calls
    refused before any task existed.
    """

    def __init__(
        self,
        task_dao: A2aTaskDAO,
        event_dao: EventDAO,
        request_event_dao: RequestEventDAO,
        catalog: A2aCatalogService,
    ):
        self.task_dao = task_dao
        self.event_dao = event_dao
        self.request_event_dao = request_event_dao
        self.catalog = catalog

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
                card, A2aUpstreamError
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
            project_uuid=project_uuid,
            route_names=route_names,
            agent_alias=agent_alias,
            state=state,
            params=params,
        )
        items = [_task_dto(*row) for row in page.items]
        return Page[A2aTaskDTO].create(items, params, total=page.total)

    async def get_refused_calls(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        agent_alias: str | None,
        _from: datetime | None,
        _to: datetime | None,
        params: Params,
        tags: list[str] | None = None,
    ) -> Page[A2aRefusedCallDTO]:
        page = await self.event_dao.get_a2a_refused_calls_paginated(
            project_uuid=project_uuid,
            route_names=route_names,
            agent_alias=agent_alias,
            _from=_from,
            _to=_to,
            params=params,
            tags=tags,
        )
        items = [_refused_call_dto(row) for row in page.items]
        return Page[A2aRefusedCallDTO].create(items, params, total=page.total)

    async def get_task_detail(
        self, project_uuid: UUID, route_name: str, agent_alias: str, task_id: str
    ) -> A2aTaskDetailDTO:
        """Return a task, the A2A invocations that named it, the states it went
        through and the LLM usage tagged with it.
        """
        row = await self.task_dao.get_with_owner_names(
            project_uuid=project_uuid,
            route_name=route_name,
            agent_alias=agent_alias,
            task_id=task_id,
        )
        if row is None:
            raise GatewayNotFoundError(
                f"A2A task '{task_id}' of '{route_name}/{agent_alias}' not found"
            )
        task = _task_dto(*row)
        since = row[0].created_at - TASK_EVENTS_SLACK
        events = await self.event_dao.get_a2a_task_events(
            project_uuid=project_uuid,
            route_name=route_name,
            agent_alias=agent_alias,
            task_id=task_id,
            since=since,
        )
        statuses = await self.event_dao.get_a2a_task_statuses(
            project_uuid=project_uuid,
            route_name=route_name,
            agent_alias=agent_alias,
            task_id=task_id,
            since=since,
        )
        llm = await self.event_dao.get_a2a_task_llm_usage(
            project_uuid=project_uuid, task_id=task_id, since=since
        )
        llm_calls = await self.event_dao.get_a2a_task_llm_calls(
            project_uuid=project_uuid,
            task_id=task_id,
            since=since,
            limit=LLM_CALLS_LIMIT,
        )
        return A2aTaskDetailDTO(
            task=task,
            events=[A2aTaskEventDTO.model_validate(e._asdict()) for e in events],
            journey=task_journey(
                [(s.timestamp, s.state, s.request_uuid) for s in statuses],
                now=datetime.now(timezone.utc),
                call_arrived_at=await self._blocking_call_arrival(
                    project_uuid, statuses
                ),
            ),
            llm=A2aTaskLlmUsageDTO(
                calls=llm.calls,
                input_tokens=int(llm.input_tokens),
                output_tokens=int(llm.output_tokens),
                cost=float(llm.cost),
                items=[_llm_call_dto(c) for c in llm_calls],
            ),
        )

    async def _blocking_call_arrival(
        self, project_uuid: UUID, statuses: list[Any]
    ) -> datetime | None:
        """When the call that showed a task's first state reached the gateway,
        if that call was a non-streaming SendMessage: the task was created
        inside it, out of the gateway's sight until the response.

        None for a streamed call, whose states the gateway saw as they came,
        or a call not recorded (yet).
        """
        if not statuses or statuses[0].method not in SEND_METHODS:
            return None
        call = await self.request_event_dao.get_request(
            project_uuid=project_uuid, request_uuid=statuses[0].request_uuid
        )
        if call is None or call.is_streaming:
            return None
        ended_at = call.timestamp
        if not isinstance(ended_at, datetime):
            return None
        return ended_at - timedelta(milliseconds=call.duration_ms)
