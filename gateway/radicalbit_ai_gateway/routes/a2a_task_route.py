from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi_pagination import Page, Params

from radicalbit_ai_gateway.models.a2a_task_dto import (
    A2aRefusedCallDTO,
    A2aRouteAgentsDTO,
    A2aTaskDetailDTO,
    A2aTaskDTO,
)
from radicalbit_ai_gateway.services.a2a_task_service import A2aTaskService
from radicalbit_ai_gateway.services.project_service import ProjectService
from radicalbit_ai_gateway.utils.request_tags import parse_tags_query


class A2aTaskRoute:
    @staticmethod
    def get_a2a_task_router(
        a2a_task_service: A2aTaskService,
        project_service: ProjectService,
    ) -> APIRouter:
        router = APIRouter(tags=['a2a_api'])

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
            return await a2a_task_service.get_agents(
                base_url=str(request.base_url),
                project_name=project.name,
                config=project_entry.config,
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
            return await a2a_task_service.get_tasks(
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
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            routes: Annotated[list[str] | None, Query()] = None,
            agent: str | None = None,
            _page: Annotated[int, Query(ge=1)] = 1,
            _limit: Annotated[int, Query(ge=1, le=100)] = 50,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ):
            await project_service.validate_exists(project_uuid)
            return await a2a_task_service.get_refused_calls(
                project_uuid=project_uuid,
                route_names=routes,
                agent_alias=agent,
                _from=datetime.fromtimestamp(_from, timezone.utc) if _from else None,
                _to=datetime.fromtimestamp(_to, timezone.utc) if _to else None,
                params=Params(page=_page, size=_limit),
                tags=tags,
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
            return await a2a_task_service.get_task_detail(
                project_uuid=project_uuid,
                route_name=route_name,
                agent_alias=agent_alias,
                task_id=task_id,
            )

        return router
