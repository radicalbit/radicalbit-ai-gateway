from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from radicalbit_ai_gateway.a2a_proxy.errors import A2aUpstreamError
from radicalbit_ai_gateway.endpoints.a2a.admission import A2aAdmissionRules
from radicalbit_ai_gateway.endpoints.common.admission import Admission, Admitted
from radicalbit_ai_gateway.endpoints.common.dependencies import (
    get_gateway_routes,
    get_request_uuid,
)
from radicalbit_ai_gateway.endpoints.common.http import endpoint
from radicalbit_ai_gateway.endpoints.common.streaming_response import (
    StreamingResponseWithStatusCode,
)
from radicalbit_ai_gateway.gateway_route.route import GatewayRoute
from radicalbit_ai_gateway.models.a2a_dispatch_result import A2aDispatchResult
from radicalbit_ai_gateway.models.a2a_proxy_dto import A2aCatalogDTO, A2aRouteTasksDTO
from radicalbit_ai_gateway.services.a2a_catalog_service import A2aCatalogService
from radicalbit_ai_gateway.services.a2a_service import A2aService
from radicalbit_ai_gateway.utils.exceptions import A2aError, AppError


def _response(result: A2aDispatchResult) -> Response:
    if result.stream is not None:
        response = StreamingResponseWithStatusCode(
            result.stream.body_iterator,
            status_code=result.status_code,
            media_type=result.media_type,
            headers=result.headers,
        )
        response.when_sent(result.stream.sent)
        return response
    if result.payload is not None:
        return JSONResponse(result.payload, status_code=result.status_code)
    return Response(
        content=result.content,
        status_code=result.status_code,
        media_type=result.media_type,
        headers=result.headers,
    )


class A2aRoute:
    @staticmethod
    def get_a2a_router(
        a2a_service: A2aService,
        catalog: A2aCatalogService,
        admission: Admission,
    ) -> APIRouter:
        router = APIRouter(tags=['a2a'])

        async def admit(
            request: Request,
            project_name: str,
            route_name: str,
            gateway_routes: dict[str, GatewayRoute],
            request_uuid: str,
        ) -> Admitted:
            return await admission.admit_caller(
                request,
                gateway_routes,
                f'{project_name}/{route_name}',
                request_uuid,
                rules=A2aAdmissionRules(a2a_service, project_name, route_name),
            )

        @router.get('/{project_name}/{route_name}/a2a/agents')
        @endpoint('a2a_catalog')
        async def a2a_catalog(
            request: Request,
            project_name: str,
            route_name: str,
            tag: str | None = None,
            skill: str | None = None,
            name: str | None = None,
            gateway_routes: dict[str, GatewayRoute] = Depends(get_gateway_routes),
            request_uuid: str = Depends(get_request_uuid),
        ) -> A2aCatalogDTO:
            await admit(request, project_name, route_name, gateway_routes, request_uuid)
            return await catalog.catalog(
                str(request.base_url),
                project_name,
                route_name,
                a2a_service.route_agents(request, project_name, route_name),
                tag,
                skill,
                name,
            )

        # Public, as agent cards are: an agent discovers its peers' cards
        # before it holds a key for them.
        @router.get(
            '/{project_name}/{route_name}/a2a/agents/{agent_id}/.well-known/agent-card.json'
        )
        async def a2a_agent_card(
            request: Request, project_name: str, route_name: str, agent_id: str
        ) -> dict[str, Any]:
            agent = a2a_service.route_agent(request, project_name, route_name, agent_id)
            try:
                return await catalog.card(
                    str(request.base_url), project_name, route_name, agent
                )
            except A2aUpstreamError as e:
                raise A2aError(e.message, 502, code='a2a_agent_unreachable') from e

        # Admitted as on /v1, with A2A's own rules. A refusal answers as a
        # JSON-RPC error over HTTP 200, with the request's id, as A2A clients
        # expect every answer of a JSON-RPC endpoint.
        @router.post('/{project_name}/{route_name}/a2a/agents/{agent_id}')
        @endpoint('a2a_request')
        async def a2a_post(
            request: Request,
            project_name: str,
            route_name: str,
            agent_id: str,
            gateway_routes: dict[str, GatewayRoute] = Depends(get_gateway_routes),
            request_uuid: str = Depends(get_request_uuid),
        ) -> Response:
            try:
                admitted = await admit(
                    request, project_name, route_name, gateway_routes, request_uuid
                )
                authorized = a2a_service.authorized(
                    request,
                    request_uuid=request_uuid,
                    project_name=project_name,
                    route_name=route_name,
                    agent_id=agent_id,
                    key_details=admitted.key_details,
                    max_hops=admitted.scope.route.gateway_route_config.a2a_max_hops,
                )
            except AppError as err:
                refusal = await a2a_service.refuse(
                    request,
                    err,
                    request_uuid=request_uuid,
                    project_name=project_name,
                    route_name=route_name,
                    agent_id=agent_id,
                )
                return _response(refusal)
            return _response(await a2a_service.dispatch(request, authorized))

        @router.get('/{project_name}/{route_name}/a2a/tasks')
        @endpoint('a2a_tasks')
        async def a2a_tasks(
            request: Request,
            project_name: str,
            route_name: str,
            gateway_routes: dict[str, GatewayRoute] = Depends(get_gateway_routes),
            request_uuid: str = Depends(get_request_uuid),
        ) -> A2aRouteTasksDTO:
            admitted = await admit(
                request, project_name, route_name, gateway_routes, request_uuid
            )
            return await a2a_service.tasks(
                request,
                project_name=project_name,
                route_name=route_name,
                key_details=admitted.key_details,
            )

        return router
