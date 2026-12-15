"""What A2A's admission keeps of its own on the shared path (see
``AdmissionRules``): the request is attributed before any check, an unknown
route answers 404 after auth, and a key not bound to the route answers 403.
"""

from fastapi import Request
from typing_extensions import override

from radicalbit_ai_gateway.endpoints.common.admission import (
    AdmissionRules,
    Authenticate,
)
from radicalbit_ai_gateway.gateway_route.route import GatewayRoute
from radicalbit_ai_gateway.services.a2a_service import A2aService
from radicalbit_ai_gateway.utils.exceptions import A2aError


class A2aAdmissionRules(AdmissionRules):
    """The admission rules of one A2A request to ``project_name/route_name``."""

    # Project budgets cap cost, which an A2A call does not spend through the
    # gateway: reading them on every call would change nothing it is allowed.
    project_limits = False

    def __init__(self, service: A2aService, project_name: str, route_name: str):
        self._service = service
        self.project_name = project_name
        self.route_name = route_name
        self.project_uuid = ''

    @override
    def opened(
        self,
        request: Request,
        route_key: str | None,
        route: GatewayRoute | None,
        request_uuid: str,
    ) -> None:
        self.project_uuid = self._service.open(
            request, self.project_name, self.route_name, request_uuid
        )

    @override
    async def unknown_route(
        self, request: Request, route_key: str | None, authenticate: Authenticate
    ) -> Exception:
        # Authenticated first: an unknown route is told only to a caller
        # with a valid key.
        await authenticate(request, self.project_uuid, self.project_name)
        return A2aError(
            f"Unknown project or route: '{self.project_name}/{self.route_name}'",
            404,
            code='a2a_route_not_found',
        )

    @override
    def not_member(self, route: GatewayRoute) -> Exception:
        return A2aError(
            f'API Key not associated with route {self.route_name}',
            403,
            code='a2a_key_not_bound',
        )
