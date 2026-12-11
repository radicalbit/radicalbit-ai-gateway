import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from radicalbit_ai_gateway.endpoints.a2a.admission import (
    A2aAdmissionRules,
    project_entry,
)
from radicalbit_ai_gateway.endpoints.common.admission import Admission, Admitted
from radicalbit_ai_gateway.endpoints.common.dependencies import (
    get_gateway_routes,
    get_request_uuid,
)
from radicalbit_ai_gateway.endpoints.common.http import endpoint
from radicalbit_ai_gateway.gateway_route.route import GatewayRoute
from radicalbit_ai_gateway.middleware.request_event_context import RequestEventContext
from radicalbit_ai_gateway.models.a2a_agent import DEFAULT_A2A_MAX_HOPS, A2aAgent
from radicalbit_ai_gateway.models.a2a_task import A2aTaskOwner
from radicalbit_ai_gateway.models.request_identity import RequestIdentity
from radicalbit_ai_gateway.services.a2a_catalog_service import (
    A2aAgentUnreachableError,
    A2aCatalogService,
)
from radicalbit_ai_gateway.services.a2a_service import A2aCall, A2aService
from radicalbit_ai_gateway.utils.app_config import get_app_config
from radicalbit_ai_gateway.utils.exceptions import A2aError, ApiKeyError, AppError

logger = logging.getLogger(get_app_config().log_config.logger_name)


def _route_agents(
    request: Request, project_name: str, route_name: str
) -> tuple[UUID, list[A2aAgent]]:
    """Return the project's uuid and the route's agents; 404 if the route
    exposes none.
    """
    entry = project_entry(request, project_name)
    agents = entry.config.get_route_a2a_agents(route_name) if entry else []
    if entry is None or not agents:
        raise A2aError(
            f"No A2A agents on '{project_name}/{route_name}'",
            404,
            code='a2a_route_not_found',
        )
    return entry.uuid, agents


def _route_agent(
    request: Request, project_name: str, route_name: str, alias: str
) -> tuple[UUID, A2aAgent]:
    project_uuid, agents = _route_agents(request, project_name, route_name)
    agent = next((a for a in agents if a.alias == alias), None)
    if agent is None:
        raise A2aError(
            f"Unknown agent '{alias}' on '{project_name}/{route_name}'",
            404,
            code='a2a_agent_not_found',
        )
    return project_uuid, agent


def _denied(err: AppError) -> str:
    """Name the admission check that refused a request, as A2A_DENIED does."""
    if isinstance(err, ApiKeyError):
        return 'unauthenticated'
    if err.code == 'a2a_key_not_bound':
        return 'not_member'
    if err.status_code == 429:
        return 'limit_exceeded'
    return 'invalid'  # unknown route or agent


def _refused_call(
    request: Request, project_name: str, route_name: str, alias: str, request_uuid: str
) -> A2aCall:
    """Return the call admission refused, under the caller's identity if both
    the key and the route are known (see ``A2aCall``).
    """
    ctx = RequestEventContext.get_or_create(request)
    entry = project_entry(request, project_name)
    if entry is None or not ctx.route_name or not ctx.api_key_uuid:
        return A2aCall(None, ctx)
    agents = entry.config.get_route_a2a_agents(route_name)
    identity = RequestIdentity(
        request_uuid=request_uuid,
        route_name=ctx.route_name,
        api_key_uuid=ctx.api_key_uuid,
        api_key_name=ctx.api_key_name,
        group_uuid=ctx.group_uuid,
        group_name=ctx.group_name,
        project_uuid=str(entry.uuid),
        project_name=project_name,
    )
    # The alias as MCP records a server: only if the route configures it.
    known = any(agent.alias == alias for agent in agents)
    return A2aCall(identity, ctx, agent=alias if known else '')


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
                rules=A2aAdmissionRules(project_name, route_name),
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
        ) -> dict[str, Any]:
            await admit(request, project_name, route_name, gateway_routes, request_uuid)
            _, agents = _route_agents(request, project_name, route_name)
            return await catalog.catalog(
                str(request.base_url),
                project_name,
                route_name,
                agents,
                tag,
                skill,
                name,
            )

        # Public, as agent cards are: an agent discovers its peers' cards
        # before it holds a key for them.
        @router.get(
            '/{project_name}/{route_name}/a2a/agents/{alias}/.well-known/agent-card.json'
        )
        async def a2a_agent_card(
            request: Request, project_name: str, route_name: str, alias: str
        ) -> dict[str, Any]:
            _, agent = _route_agent(request, project_name, route_name, alias)
            try:
                return await catalog.card(
                    str(request.base_url), project_name, route_name, agent
                )
            except A2aAgentUnreachableError as exc:
                raise A2aError(str(exc), 502, code='a2a_agent_unreachable') from exc

        # Refusals answer as JSON-RPC errors over HTTP 200, with the request's
        # id, as A2A clients expect every answer of a JSON-RPC endpoint.
        @router.post('/{project_name}/{route_name}/a2a/agents/{alias}')
        @endpoint('a2a_request')
        async def a2a_post(
            request: Request,
            project_name: str,
            route_name: str,
            alias: str,
            gateway_routes: dict[str, GatewayRoute] = Depends(get_gateway_routes),
            request_uuid: str = Depends(get_request_uuid),
        ) -> Response:
            raw_body = await request.body()
            try:
                admitted = await admit(
                    request, project_name, route_name, gateway_routes, request_uuid
                )
                project_uuid, agent = _route_agent(
                    request, project_name, route_name, alias
                )
            except AppError as err:
                logger.warning('A2A request refused: %s', err.log_message)
                return a2a_service.refuse(
                    raw_body,
                    err.client_message,
                    _refused_call(
                        request, project_name, route_name, alias, request_uuid
                    ),
                    _denied(err),
                )
            key_details = admitted.key_details
            return await a2a_service.handle(
                project_uuid=project_uuid,
                route_name=route_name,
                agent=agent,
                owner=A2aTaskOwner(
                    UUID(key_details.api_key_uuid), UUID(key_details.group_uuid)
                ),
                max_hops=admitted.scope.route.gateway_route_config.a2a_max_hops
                or DEFAULT_A2A_MAX_HOPS,
                raw_body=raw_body,
                headers=request.headers,
                call=A2aCall(
                    admitted.scope.identity, RequestEventContext.get_or_create(request)
                ),
            )

        @router.get('/{project_name}/{route_name}/a2a/tasks')
        @endpoint('a2a_tasks')
        async def a2a_tasks(
            request: Request,
            project_name: str,
            route_name: str,
            gateway_routes: dict[str, GatewayRoute] = Depends(get_gateway_routes),
            request_uuid: str = Depends(get_request_uuid),
        ) -> dict[str, Any]:
            admitted = await admit(
                request, project_name, route_name, gateway_routes, request_uuid
            )
            project_uuid, _ = _route_agents(request, project_name, route_name)
            tasks = await a2a_service.tasks(
                project_uuid, route_name, UUID(admitted.key_details.api_key_uuid)
            )
            return {'tasks': tasks}

        return router
