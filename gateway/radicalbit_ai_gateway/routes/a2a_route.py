import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.sse import EventSourceResponse
from fastapi_pagination import Page, Params

from radicalbit_ai_gateway.models.a2a_admin_dto import (
    A2aKeyUsageDTO,
    A2aRefusedCallDTO,
    A2aRouteAgentsDTO,
    A2aTaskDetailDTO,
    A2aTaskDTO,
)
from radicalbit_ai_gateway.services.a2a_admin_service import A2aAdminService, A2aGroupBy
from radicalbit_ai_gateway.services.project_service import ProjectService
from radicalbit_ai_gateway.utils.request_tags import parse_tags_query
from radicalbit_ai_gateway.utils.sse_params import (
    compute_sse_time_range,
    validate_sse_params,
)


class A2aAdminRoute:
    @staticmethod
    def get_a2a_admin_router(
        a2a_admin_service: A2aAdminService,
        project_service: ProjectService,
    ) -> APIRouter:
        router = APIRouter(tags=['a2a_api'])

        async def validate_project_exists(project_uuid: UUID) -> None:
            """Fail an unknown project before a stream opens: inside the
            generator a 404 could no longer reach the caller.
            """
            await project_service.validate_exists(project_uuid)

        @router.get(
            '/projects/{project_uuid}/a2a/agents',
            status_code=200,
            response_model=list[A2aRouteAgentsDTO],
        )
        async def get_a2a_agents(project_uuid: UUID, request: Request):
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                return []
            return await a2a_admin_service.get_agents(
                str(request.base_url), project.name, project_entry.config
            )

        @router.get(
            '/projects/{project_uuid}/a2a/tasks',
            status_code=200,
            response_model=Page[A2aTaskDTO],
        )
        async def get_a2a_tasks(
            project_uuid: UUID,
            routes: Annotated[list[str] | None, Query()] = None,
            agent: str | None = None,
            state: str | None = None,
            _page: Annotated[int, Query(ge=1)] = 1,
            _limit: Annotated[int, Query(ge=1, le=100)] = 50,
        ):
            await project_service.validate_exists(project_uuid)
            return await a2a_admin_service.get_tasks(
                project_uuid=project_uuid,
                route_names=routes,
                agent_alias=agent,
                state=state,
                params=Params(page=_page, size=_limit),
            )

        @router.get(
            '/projects/{project_uuid}/a2a/refused-calls',
            status_code=200,
            response_model=Page[A2aRefusedCallDTO],
        )
        async def get_a2a_refused_calls(
            project_uuid: UUID,
            routes: Annotated[list[str] | None, Query()] = None,
            agent: str | None = None,
            _page: Annotated[int, Query(ge=1)] = 1,
            _limit: Annotated[int, Query(ge=1, le=100)] = 50,
        ):
            await project_service.validate_exists(project_uuid)
            return await a2a_admin_service.get_refused_calls(
                project_uuid=project_uuid,
                route_names=routes,
                agent_alias=agent,
                params=Params(page=_page, size=_limit),
            )

        @router.get(
            '/projects/{project_uuid}/a2a/tasks/{route_name}/{agent_alias}/{task_id}',
            status_code=200,
            response_model=A2aTaskDetailDTO,
        )
        async def get_a2a_task(
            project_uuid: UUID, route_name: str, agent_alias: str, task_id: str
        ):
            await project_service.validate_exists(project_uuid)
            return await a2a_admin_service.get_task_detail(
                project_uuid, route_name, agent_alias, task_id
            )

        @router.get(
            '/projects/{project_uuid}/usage/a2a/keys',
            status_code=200,
            response_model=Page[A2aKeyUsageDTO],
        )
        async def get_a2a_key_usage(
            project_uuid: UUID,
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            routes: Annotated[list[str] | None, Query()] = None,
            _page: Annotated[int, Query(ge=1)] = 1,
            _limit: Annotated[int, Query(ge=1, le=100)] = 50,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ):
            await project_service.validate_exists(project_uuid)
            return await a2a_admin_service.get_key_usage(
                project_uuid=project_uuid,
                route_names=routes,
                _from=datetime.fromtimestamp(_from, timezone.utc) if _from else None,
                _to=datetime.fromtimestamp(_to, timezone.utc) if _to else None,
                params=Params(page=_page, size=_limit),
                tags=tags,
            )

        async def chart_ticks(
            project_uuid: UUID,
            group_by: A2aGroupBy,
            entity_value: str | None,
            routes: list[str] | None,
            _gte: int | None,
            _from: int | None,
            _to: int | None,
            tags: list[str] | None,
        ) -> AsyncIterator[dict[str, Any]]:
            """Stream the A2A invocations chart, refreshed every tick."""
            while True:
                # Recomputed every tick, so a rolling look-back really rolls.
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await a2a_admin_service.get_chart_data(
                    project_uuid=project_uuid,
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    group_by=group_by,
                    entity_value=entity_value,
                    tags=tags,
                )
                yield result.model_dump(by_alias=True)
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/a2a/agents/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_a2a_agents_chart(
            project_uuid: UUID,
            routes: Annotated[list[str] | None, Query()] = None,
            _gte: Annotated[
                int | None,
                Query(
                    description='Seconds to look back from now (mutually exclusive with _from/_to)'
                ),
            ] = None,
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            group_by: A2aGroupBy = Query('agents'),
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
            _: None = Depends(validate_sse_params),
            __: None = Depends(validate_project_exists),
        ) -> AsyncIterator[dict[str, Any]]:
            async for tick in chart_ticks(
                project_uuid, group_by, None, routes, _gte, _from, _to, tags
            ):
                yield tick

        @router.get(
            '/projects/{project_uuid}/routes/a2a/agents/agent/{alias}/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_a2a_agents_chart_by_agent(
            project_uuid: UUID,
            alias: str,
            routes: Annotated[list[str] | None, Query()] = None,
            _gte: Annotated[
                int | None,
                Query(
                    description='Seconds to look back from now (mutually exclusive with _from/_to)'
                ),
            ] = None,
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
            _: None = Depends(validate_sse_params),
            __: None = Depends(validate_project_exists),
        ) -> AsyncIterator[dict[str, Any]]:
            async for tick in chart_ticks(
                project_uuid, 'agents', alias, routes, _gte, _from, _to, tags
            ):
                yield tick

        @router.get(
            '/projects/{project_uuid}/routes/a2a/agents/group/{group_uuid}/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_a2a_agents_chart_by_group(
            project_uuid: UUID,
            group_uuid: UUID,
            routes: Annotated[list[str] | None, Query()] = None,
            _gte: Annotated[
                int | None,
                Query(
                    description='Seconds to look back from now (mutually exclusive with _from/_to)'
                ),
            ] = None,
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
            _: None = Depends(validate_sse_params),
            __: None = Depends(validate_project_exists),
        ) -> AsyncIterator[dict[str, Any]]:
            async for tick in chart_ticks(
                project_uuid, 'groups', str(group_uuid), routes, _gte, _from, _to, tags
            ):
                yield tick

        @router.get(
            '/projects/{project_uuid}/routes/a2a/agents/key/{key_uuid}/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_a2a_agents_chart_by_key(
            project_uuid: UUID,
            key_uuid: UUID,
            routes: Annotated[list[str] | None, Query()] = None,
            _gte: Annotated[
                int | None,
                Query(
                    description='Seconds to look back from now (mutually exclusive with _from/_to)'
                ),
            ] = None,
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
            _: None = Depends(validate_sse_params),
            __: None = Depends(validate_project_exists),
        ) -> AsyncIterator[dict[str, Any]]:
            async for tick in chart_ticks(
                project_uuid, 'keys', str(key_uuid), routes, _gte, _from, _to, tags
            ):
                yield tick

        return router
