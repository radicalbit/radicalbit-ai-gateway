import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timezone
import logging
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.sse import EventSourceResponse

from radicalbit_ai_gateway.db.database import run_from_worker
from radicalbit_ai_gateway.models.event_dto import (
    CostChartDataDTO,
    CostDataDTO,
    EventsDTO,
    InvocationChartDataDTO,
    LastNEvents,
    ModelCostDTO,
    MostExpensiveRouteDTO,
    MostRequestedErrorRouteDTO,
    MostRequestedRouteDTO,
    RequestChartDataDTO,
    RequestGroupedChartDataDTO,
    TokenChartDataDTO,
    WindowStatus,
)
from radicalbit_ai_gateway.models.gateway_config import GatewayConfig
from radicalbit_ai_gateway.models.gateway_route_out import GatewayRouteOut
from radicalbit_ai_gateway.models.guardrails import JudgeGuardrail, JudgeParameter
from radicalbit_ai_gateway.models.model import Model
from radicalbit_ai_gateway.models.project_entry import ProjectEntry
from radicalbit_ai_gateway.models.prompt_dto import (
    PromptCategory,
    PromptItemOut,
    RoutePromptsOut,
)
from radicalbit_ai_gateway.prompt_manager import PromptManager
from radicalbit_ai_gateway.services.a2a_usage_service import A2aUsageService
from radicalbit_ai_gateway.services.event_service import EventService
from radicalbit_ai_gateway.services.mcp_usage_service import McpUsageService
from radicalbit_ai_gateway.services.project_service import ProjectService
from radicalbit_ai_gateway.services.request_event_service import RequestEventService
from radicalbit_ai_gateway.utils.app_config import get_app_config
from radicalbit_ai_gateway.utils.chart_utils import determine_granularity
from radicalbit_ai_gateway.utils.exceptions import GatewayNotFoundError
from radicalbit_ai_gateway.utils.request_tags import parse_tags_query
from radicalbit_ai_gateway.utils.sse_params import (
    compute_sse_time_range,
    validate_sse_params,
)
from radicalbit_ai_gateway.utils.token_encoding import count_tokens

app_config = get_app_config()
logger = logging.getLogger(app_config.log_config.logger_name)


def _build_chat_prompt_item(model_obj: Model) -> PromptItemOut:
    prompt_text = model_obj.effective_prompt
    tokens = count_tokens(prompt_text or '', model_obj.model)
    return PromptItemOut(
        category=PromptCategory.CHAT_MODEL,
        model_id=model_obj.model_id,
        model_name=model_obj.model,
        prompt=prompt_text,
        tokens=tokens,
    )


def _build_judge_prompt_item(
    gname: str, judge_params: JudgeParameter, config: GatewayConfig
) -> PromptItemOut:
    judge_model = config.chat_models_by_id.get(judge_params.model_id)
    model_name = judge_model.model if judge_model else judge_params.model_id
    prompt_text = judge_params.prompt
    prompt_manager = PromptManager.get_global()
    # A judge sets exactly one of prompt and prompt_ref.
    if (
        prompt_text is None
        and judge_params.prompt_ref is not None
        and judge_params.prompt_ref != ''
        and prompt_manager
    ):
        try:
            prompt_text = prompt_manager.get_judge_prompt(judge_params.prompt_ref)
        except FileNotFoundError:
            logger.warning('Judge prompt not found: %s', judge_params.prompt_ref)
    tokens = count_tokens(prompt_text or '', model_name)
    return PromptItemOut(
        category=PromptCategory.GUARDRAIL_JUDGE,
        model_id=judge_params.model_id,
        model_name=model_name,
        guardrail_name=gname,
        prompt=prompt_text,
        tokens=tokens,
    )


def _get_route_prompts(route_name: str, config: GatewayConfig) -> RoutePromptsOut:
    route_config = config.routes[route_name]
    chat_items = [
        _build_chat_prompt_item(model)
        for model_id in (route_config.chat_models or [])
        if (model := config.chat_models_by_id.get(model_id)) is not None
    ]
    global_guardrails = {g.name: g for g in (config.guardrails or [])}
    judge_items = [
        _build_judge_prompt_item(gname, guardrail.parameters, config)
        for gname in (route_config.guardrails or [])
        if (guardrail := global_guardrails.get(gname)) is not None
        and isinstance(guardrail, JudgeGuardrail)
    ]
    return RoutePromptsOut(route_name=route_name, prompts=chat_items + judge_items)


class DashboardRoute:
    @staticmethod
    def get_dashboard_router(  # noqa: C901
        event_service: EventService,
        request_event_service: RequestEventService,
        project_service: ProjectService,
        mcp_usage_service: McpUsageService,
        a2a_usage_service: A2aUsageService,
    ) -> APIRouter:
        router = APIRouter(tags=['dashboard_api'])

        async def validate_project_exists(project_uuid: UUID) -> None:
            """Fail an unknown project before the stream opens.

            Inside the generator the response has already started, so a 404
            could no longer reach the caller.
            """
            await project_service.validate_exists(project_uuid)

        @router.get(
            '/projects/{project_uuid}/metrics',
            status_code=200,
            response_model=EventsDTO,
            response_model_exclude_none=True,
        )
        async def get_route_total_metrics(
            project_uuid: UUID,
            request: Request,
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ):
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                return EventsDTO(request_error_percentage=0.0)
            return await event_service.get_total_counter(
                project_uuid=project_uuid,
                config=project_entry.config,
                _from=datetime.fromtimestamp(_from) if _from else None,
                _to=datetime.fromtimestamp(_to) if _to else None,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes',
            status_code=200,
            response_model=list[GatewayRouteOut],
            response_model_exclude_none=True,
        )
        async def get_all_routes_config_with_metrics(
            project_uuid: UUID,
            request: Request,
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            include_groups: bool = False,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ):
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                return []
            return await event_service.get_total_counter_per_route(
                project_uuid=project_uuid,
                project_name=project.name,
                config=project_entry.config,
                include_groups=include_groups,
                _from=datetime.fromtimestamp(_from) if _from else None,
                _to=datetime.fromtimestamp(_to) if _to else None,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes/{route_name}',
            status_code=200,
            response_model=GatewayRouteOut,
            response_model_exclude_none=True,
        )
        async def get_route_config_with_metrics_by_name(
            project_uuid: UUID,
            route_name: str,
            request: Request,
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            include_groups: bool = False,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ):
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            if route_name not in project_entry.config.routes:
                raise GatewayNotFoundError(
                    f'Route {route_name} not found in project {project.name}'
                )
            return await event_service.get_counter_per_route(
                project_uuid=project_uuid,
                project_name=project.name,
                config=project_entry.config,
                route_name=route_name,
                include_groups=include_groups,
                _from=datetime.fromtimestamp(_from) if _from else None,
                _to=datetime.fromtimestamp(_to) if _to else None,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes/{route_name}/events',
            status_code=200,
            response_model=LastNEvents,
            response_model_exclude_none=True,
        )
        async def get_n_last_events(
            project_uuid: UUID,
            route_name: str,
            request: Request,
            n: int = Query(10),
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ):
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            if route_name not in project_entry.config.routes:
                raise GatewayNotFoundError(
                    f'Route {route_name} not found in project {project.name}'
                )
            return await event_service.get_latest_n_per_event_type(
                project_uuid=project_uuid,
                config=project_entry.config,
                route_name=route_name,
                n=n,
                _from=datetime.fromtimestamp(_from) if _from else None,
                _to=datetime.fromtimestamp(_to) if _to else None,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes/{route_name}/costs/chart',
            status_code=200,
            response_model=CostChartDataDTO,
            response_model_exclude_none=True,
        )
        async def get_costs_chart_data(
            project_uuid: UUID,
            route_name: str,
            request: Request,
            _from: Annotated[datetime | None, Query()] = None,
            _to: Annotated[datetime | None, Query()] = None,
            group_by: Literal['keys', 'groups', 'models'] = Query(),
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ):
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            if route_name not in project_entry.config.routes:
                raise GatewayNotFoundError(
                    f'Route {route_name} not found in project {project.name}'
                )
            return await event_service.get_costs_chart_data(
                project_uuid=project_uuid,
                route_names=[route_name],
                _from=_from,
                _to=_to,
                group_by=group_by,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes/{route_name}/costs/summary',
            status_code=200,
            response_model=CostDataDTO,
            response_model_exclude_none=True,
        )
        async def get_chart_data_with_cache(
            project_uuid: UUID,
            route_name: str,
            request: Request,
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            _with_saved_tokens: bool = Query(False),
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ):
            project = await project_service.get_by_uuid(project_uuid)
            project_entry: object = request.app.state.project_configs.get(project.name)
            if not isinstance(project_entry, ProjectEntry):
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            if route_name not in project_entry.config.routes:
                raise GatewayNotFoundError(
                    f'Route {route_name} not found in project {project.name}'
                )
            return await event_service.get_summary_costs(
                project_uuid=project_uuid,
                config=project_entry.config,
                route_names=[route_name],
                _from=datetime.fromtimestamp(_from, timezone.utc) if _from else None,
                _to=datetime.fromtimestamp(_to, timezone.utc) if _to else None,
                _with_saved_tokens=_with_saved_tokens,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes/{route_name}/tokens/chart',
            status_code=200,
            response_model=TokenChartDataDTO,
            response_model_exclude_none=True,
        )
        async def get_token_chart_data(
            project_uuid: UUID,
            route_name: str,
            request: Request,
            _from: Annotated[datetime | None, Query()] = None,
            _to: Annotated[datetime | None, Query()] = None,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ):
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            if route_name not in project_entry.config.routes:
                raise GatewayNotFoundError(
                    f'Route {route_name} not found in project {project.name}'
                )
            granularity = determine_granularity(_from, _to)
            return await event_service.get_token_chart_data(
                project_uuid=project_uuid,
                route_names=[route_name],
                _from=_from,
                _to=_to,
                granularity=granularity,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes/tokens/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_tokens(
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
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
            _: None = Depends(validate_sse_params),
        ) -> AsyncIterator[dict[str, Any]]:
            await project_service.validate_exists(project_uuid)
            while True:
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                granularity = determine_granularity(from_datetime, to_datetime)
                result = await event_service.get_token_chart_data(
                    project_uuid=project_uuid,
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    granularity=granularity,
                    tags=tags,
                )
                yield result.model_dump(by_alias=True)
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/{route_name}/requests/chart',
            status_code=200,
            response_model=RequestChartDataDTO | RequestGroupedChartDataDTO,
            response_model_exclude_none=True,
        )
        async def get_request_chart_data(
            project_uuid: UUID,
            route_name: str,
            request: Request,
            _from: Annotated[datetime | None, Query()] = None,
            _to: Annotated[datetime | None, Query()] = None,
            show_errors: Annotated[bool, Query()] = False,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ):
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            if route_name not in project_entry.config.routes:
                raise GatewayNotFoundError(
                    f'Route {route_name} not found in project {project.name}'
                )
            granularity = determine_granularity(_from, _to)
            if show_errors:
                return await request_event_service.get_request_grouped_chart_data(
                    project_uuid=project_uuid,
                    route_name=route_name,
                    _from=_from,
                    _to=_to,
                    granularity=granularity,
                    tags=tags,
                )
            return await request_event_service.get_request_chart_data(
                project_uuid=project_uuid,
                route_name=route_name,
                _from=_from,
                _to=_to,
                granularity=granularity,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes/{route_name}/invocations/chart',
            status_code=200,
            response_model=InvocationChartDataDTO,
            response_model_exclude_none=True,
        )
        async def get_invocation_chart_data(
            project_uuid: UUID,
            route_name: str,
            request: Request,
            _from: Annotated[datetime | None, Query()] = None,
            _to: Annotated[datetime | None, Query()] = None,
            include_models: Annotated[bool, Query()] = False,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ):
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            if route_name not in project_entry.config.routes:
                raise GatewayNotFoundError(
                    f'Route {route_name} not found in project {project.name}'
                )
            granularity = determine_granularity(_from, _to)
            return await event_service.get_invocation_chart_data(
                project_uuid=project_uuid,
                route_names=[route_name],
                _from=_from,
                _to=_to,
                granularity=granularity,
                include_models=include_models,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes/{route_name}/prompts',
            status_code=200,
            response_model=RoutePromptsOut,
            response_model_exclude_none=True,
        )
        def get_route_prompts(
            project_uuid: UUID,
            route_name: str,
            request: Request,
        ):
            project = run_from_worker(project_service.get_by_uuid, project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            if route_name not in project_entry.config.routes:
                raise GatewayNotFoundError(
                    f'Route {route_name} not found in project {project.name}'
                )
            return _get_route_prompts(route_name, project_entry.config)

        @router.get(
            '/projects/{project_uuid}/routes/limits/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_limits_progress(
            project_uuid: UUID,
            request: Request,
            routes: Annotated[list[str] | None, Query()] = None,
            window_statuses: Annotated[list[WindowStatus] | None, Query()] = None,
        ) -> AsyncIterator[list[dict[str, Any]]]:
            project = await project_service.get_by_uuid(project_uuid)
            project_gateway_routes = {
                k: v
                for k, v in request.app.state.routes.items()
                if k.startswith(f'{project.name}/')
            }
            while True:
                results = await event_service.get_route_limits_progress(
                    project_gateway_routes, project.name, routes, window_statuses
                )
                yield [r.model_dump(exclude_none=True, by_alias=True) for r in results]
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/invocations/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_invocations(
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
            include_models: Annotated[bool, Query()] = False,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
            _: None = Depends(validate_sse_params),
        ) -> AsyncIterator[dict[str, Any]]:
            await project_service.validate_exists(project_uuid)
            while True:
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                granularity = determine_granularity(from_datetime, to_datetime)
                result = await event_service.get_invocation_chart_data(
                    project_uuid=project_uuid,
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    granularity=granularity,
                    include_models=include_models,
                    tags=tags,
                )
                yield result.model_dump(by_alias=True)
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/most-requested/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_most_requested_route(
            project_uuid: UUID,
            request: Request,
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
        ) -> AsyncIterator[MostRequestedRouteDTO | dict[str, Any]]:
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            while True:
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await request_event_service.get_most_requested_route(
                    project_uuid=project_uuid,
                    config=project_entry.config,
                    _from=from_datetime,
                    _to=to_datetime,
                    tags=tags,
                )
                yield result if result is not None else {}
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/most-requested-error/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_most_requested_error_route(
            project_uuid: UUID,
            request: Request,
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
        ) -> AsyncIterator[MostRequestedErrorRouteDTO | dict[str, Any]]:
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            while True:
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await request_event_service.get_most_requested_error_route(
                    project_uuid=project_uuid,
                    config=project_entry.config,
                    _from=from_datetime,
                    _to=to_datetime,
                    tags=tags,
                )
                yield result if result is not None else {}
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/costs/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_costs_chart(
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
            group_by: Literal['keys', 'groups', 'models'] = Query(),
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
            _: None = Depends(validate_sse_params),
        ) -> AsyncIterator[dict[str, Any]]:
            await project_service.validate_exists(project_uuid)
            while True:
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await event_service.get_costs_chart_data(
                    project_uuid=project_uuid,
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    group_by=group_by,
                    tags=tags,
                )
                yield result.model_dump(by_alias=True)
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/costs/key/{key_uuid}/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_costs_chart_by_key(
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
        ) -> AsyncIterator[dict[str, Any]]:
            await project_service.validate_exists(project_uuid)
            while True:
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await event_service.get_costs_chart_data_by_route(
                    project_uuid=project_uuid,
                    entity_column='API_KEY_UUID',
                    entity_value=str(key_uuid),
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    tags=tags,
                )
                yield result.model_dump(by_alias=True)
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/costs/group/{group_uuid}/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_costs_chart_by_group(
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
        ) -> AsyncIterator[dict[str, Any]]:
            await project_service.validate_exists(project_uuid)
            while True:
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await event_service.get_costs_chart_data_by_route(
                    project_uuid=project_uuid,
                    entity_column='GROUP_UUID',
                    entity_value=str(group_uuid),
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    tags=tags,
                )
                yield result.model_dump(by_alias=True)
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/costs/model/{model_id}/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_costs_chart_by_model(
            project_uuid: UUID,
            model_id: str,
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
        ) -> AsyncIterator[dict[str, Any]]:
            await project_service.validate_exists(project_uuid)
            while True:
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await event_service.get_costs_chart_data_by_route(
                    project_uuid=project_uuid,
                    entity_column='MODEL_ID',
                    entity_value=model_id,
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    tags=tags,
                )
                yield result.model_dump(by_alias=True)
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/costs/model/{model_id}/breakdown',
            status_code=200,
            response_model=list[ModelCostDTO],
        )
        async def get_cost_breakdown_by_model(
            project_uuid: UUID,
            model_id: str,
            timestamp: int,
            granularity: Literal['hours', 'days', 'weeks', 'months'],
            routes: Annotated[list[str] | None, Query()] = None,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ) -> list[ModelCostDTO]:
            await project_service.validate_exists(project_uuid)
            return await event_service.get_cost_breakdown(
                project_uuid=project_uuid,
                entity_column='MODEL_ID',
                entity_value=model_id,
                timestamp=timestamp,
                granularity=granularity,
                routes=routes,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes/costs/key/{key_uuid}/breakdown',
            status_code=200,
            response_model=list[ModelCostDTO],
        )
        async def get_cost_breakdown_by_key(
            project_uuid: UUID,
            key_uuid: UUID,
            timestamp: int,
            granularity: Literal['hours', 'days', 'weeks', 'months'],
            routes: Annotated[list[str] | None, Query()] = None,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ) -> list[ModelCostDTO]:
            await project_service.validate_exists(project_uuid)
            return await event_service.get_cost_breakdown(
                project_uuid=project_uuid,
                entity_column='API_KEY_UUID',
                entity_value=str(key_uuid),
                timestamp=timestamp,
                granularity=granularity,
                routes=routes,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes/costs/group/{group_uuid}/breakdown',
            status_code=200,
            response_model=list[ModelCostDTO],
        )
        async def get_cost_breakdown_by_group(
            project_uuid: UUID,
            group_uuid: UUID,
            timestamp: int,
            granularity: Literal['hours', 'days', 'weeks', 'months'],
            routes: Annotated[list[str] | None, Query()] = None,
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
        ) -> list[ModelCostDTO]:
            await project_service.validate_exists(project_uuid)
            return await event_service.get_cost_breakdown(
                project_uuid=project_uuid,
                entity_column='GROUP_UUID',
                entity_value=str(group_uuid),
                timestamp=timestamp,
                granularity=granularity,
                routes=routes,
                tags=tags,
            )

        @router.get(
            '/projects/{project_uuid}/routes/costs/summary/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_costs_summary(
            project_uuid: UUID,
            request: Request,
            routes: Annotated[list[str] | None, Query()] = None,
            _gte: Annotated[
                int | None,
                Query(
                    description='Seconds to look back from now (mutually exclusive with _from/_to)'
                ),
            ] = None,
            _from: Annotated[int | None, Query()] = None,
            _to: Annotated[int | None, Query()] = None,
            _with_saved_tokens: bool = Query(False),
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
            _: None = Depends(validate_sse_params),
        ) -> AsyncIterator[dict[str, Any]]:
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            while True:
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await event_service.get_summary_costs(
                    project_uuid=project_uuid,
                    config=project_entry.config,
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    _with_saved_tokens=_with_saved_tokens,
                    tags=tags,
                )
                yield result.model_dump(exclude_none=True, by_alias=True)
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/most-expensive/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_most_expensive_route(
            project_uuid: UUID,
            request: Request,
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
        ) -> AsyncIterator[MostExpensiveRouteDTO | dict[str, Any]]:
            project = await project_service.get_by_uuid(project_uuid)
            project_entry = request.app.state.project_configs.get(project.name)
            if not project_entry:
                raise GatewayNotFoundError(
                    f'No active configuration for project {project.name}'
                )
            while True:
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await event_service.get_most_expensive_route(
                    project_uuid=project_uuid,
                    config=project_entry.config,
                    _from=from_datetime,
                    _to=to_datetime,
                    tags=tags,
                )
                yield result if result is not None else {}
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/mcp/servers/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_mcp_servers_chart(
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
            group_by: Literal['services', 'groups', 'keys'] = Query('services'),
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
            _: None = Depends(validate_sse_params),
            __: None = Depends(validate_project_exists),
        ) -> AsyncIterator[dict[str, Any]]:
            while True:
                # Recomputed every tick, so a rolling look-back really rolls.
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await mcp_usage_service.get_mcp_server_chart_data(
                    project_uuid=project_uuid,
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    group_by=group_by,
                    tags=tags,
                )
                yield result.model_dump(by_alias=True)
                await asyncio.sleep(10)

        async def mcp_entity_ticks(
            project_uuid: UUID,
            group_by: Literal['services', 'groups', 'keys'],
            entity_value: str,
            routes: list[str] | None,
            _gte: int | None,
            _from: int | None,
            _to: int | None,
            tags: list[str] | None,
        ) -> AsyncIterator[dict[str, Any]]:
            """One entity's chart, refreshed every tick.

            Shared by the three drill-down streams so they cannot drift on
            the window or the polling interval.
            """
            while True:
                # Recomputed every tick, so a rolling look-back really rolls.
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await mcp_usage_service.get_mcp_server_chart_data_by_entity(
                    project_uuid=project_uuid,
                    group_by=group_by,
                    entity_value=entity_value,
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    tags=tags,
                )
                yield result.model_dump(by_alias=True)
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/mcp/servers/service/{alias}/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_mcp_servers_chart_by_service(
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
            async for tick in mcp_entity_ticks(
                project_uuid=project_uuid,
                group_by='services',
                entity_value=alias,
                routes=routes,
                _gte=_gte,
                _from=_from,
                _to=_to,
                tags=tags,
            ):
                yield tick

        @router.get(
            '/projects/{project_uuid}/routes/mcp/servers/group/{group_uuid}/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_mcp_servers_chart_by_group(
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
            async for tick in mcp_entity_ticks(
                project_uuid=project_uuid,
                group_by='groups',
                entity_value=str(group_uuid),
                routes=routes,
                _gte=_gte,
                _from=_from,
                _to=_to,
                tags=tags,
            ):
                yield tick

        @router.get(
            '/projects/{project_uuid}/routes/mcp/servers/key/{key_uuid}/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_mcp_servers_chart_by_key(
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
            async for tick in mcp_entity_ticks(
                project_uuid=project_uuid,
                group_by='keys',
                entity_value=str(key_uuid),
                routes=routes,
                _gte=_gte,
                _from=_from,
                _to=_to,
                tags=tags,
            ):
                yield tick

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
            group_by: Literal['agents', 'groups', 'keys'] = Query('agents'),
            tags: Annotated[list[str] | None, Depends(parse_tags_query)] = None,
            _: None = Depends(validate_sse_params),
            __: None = Depends(validate_project_exists),
        ) -> AsyncIterator[dict[str, Any]]:
            while True:
                # Recomputed every tick, so a rolling look-back really rolls.
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await a2a_usage_service.get_a2a_agent_chart_data(
                    project_uuid=project_uuid,
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    group_by=group_by,
                    tags=tags,
                )
                yield result.model_dump(by_alias=True)
                await asyncio.sleep(10)

        async def a2a_entity_ticks(
            project_uuid: UUID,
            group_by: Literal['agents', 'groups', 'keys'],
            entity_value: str,
            routes: list[str] | None,
            _gte: int | None,
            _from: int | None,
            _to: int | None,
            tags: list[str] | None,
        ) -> AsyncIterator[dict[str, Any]]:
            """One entity's A2A chart, refreshed every tick."""
            while True:
                # Recomputed every tick, so a rolling look-back really rolls.
                from_datetime, to_datetime = compute_sse_time_range(_gte, _from, _to)
                result = await a2a_usage_service.get_a2a_agent_chart_data_by_entity(
                    project_uuid=project_uuid,
                    group_by=group_by,
                    entity_value=entity_value,
                    route_names=routes,
                    _from=from_datetime,
                    _to=to_datetime,
                    tags=tags,
                )
                yield result.model_dump(by_alias=True)
                await asyncio.sleep(10)

        @router.get(
            '/projects/{project_uuid}/routes/a2a/agents/agent/{agent_id}/stream',
            status_code=200,
            response_class=EventSourceResponse,
        )
        async def stream_a2a_agents_chart_by_agent(
            project_uuid: UUID,
            agent_id: str,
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
            async for tick in a2a_entity_ticks(
                project_uuid=project_uuid,
                group_by='agents',
                entity_value=agent_id,
                routes=routes,
                _gte=_gte,
                _from=_from,
                _to=_to,
                tags=tags,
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
            async for tick in a2a_entity_ticks(
                project_uuid=project_uuid,
                group_by='groups',
                entity_value=str(group_uuid),
                routes=routes,
                _gte=_gte,
                _from=_from,
                _to=_to,
                tags=tags,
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
            async for tick in a2a_entity_ticks(
                project_uuid=project_uuid,
                group_by='keys',
                entity_value=str(key_uuid),
                routes=routes,
                _gte=_gte,
                _from=_from,
                _to=_to,
                tags=tags,
            ):
                yield tick

        return router
