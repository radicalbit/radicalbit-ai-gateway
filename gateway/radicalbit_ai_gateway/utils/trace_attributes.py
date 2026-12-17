from collections.abc import Awaitable, Callable, Mapping
from enum import Enum
from functools import wraps
from typing import Any, ParamSpec, TypeVar

from opentelemetry.context import get_value

from radicalbit_ai_gateway.telemetry.tracing import set_association_properties

T = TypeVar('T')
P = ParamSpec('P')


class OperationCategory(str, Enum):
    ENDPOINT = 'endpoint'
    AUTH = 'auth'
    ROUTING = 'routing'
    PREPROCESSING = 'preprocessing'
    GUARDRAIL_INPUT = 'guardrail_input'
    GUARDRAIL_OUTPUT = 'guardrail_output'
    CACHE = 'cache'
    LIMITING = 'limiting'
    INVOCATION = 'invocation'


def _merge_association_properties(new_properties: dict[str, Any]) -> None:
    """Merge new properties into existing association_properties without losing
    previously-set values. set_association_properties replaces the entire
    dict, so we must read-merge-write.
    """
    existing = get_value('association_properties')
    merged = {
        **(existing if isinstance(existing, Mapping) else {}),
        **new_properties,
    }
    set_association_properties(merged)


def set_operation_category(category: OperationCategory) -> None:
    _merge_association_properties({'rb.gateway.operation_category': category.value})


def set_streaming() -> None:
    _merge_association_properties({'rb.gateway.is_streaming': 'true'})


def set_trace_attributes(
    request_uuid: str | None = None,
    route_name: str | None = None,
    api_key_uuid: str | None = None,
    api_key_name: str | None = None,
    group_uuid: str | None = None,
    group_name: str | None = None,
    project_uuid: str | None = None,
    project_name: str | None = None,
    tags: list[str] | None = None,
) -> None:
    properties = {
        'request_uuid': request_uuid,
        'route_name': route_name,
        'api_key_uuid': api_key_uuid,
        'api_key_name': api_key_name,
        'group_uuid': group_uuid,
        'group_name': group_name,
        'project_uuid': project_uuid,
        'project_name': project_name,
        'tags': ','.join(tags) if tags else None,
    }
    properties = {k: v for k, v in properties.items() if v is not None}
    if properties:
        _merge_association_properties(properties)


def set_mcp_attributes(
    method: str | None = None,
    alias: str | None = None,
    target: str | None = None,
    error_code: int | None = None,
    upstream_failed: str | None = None,
    denied: str | None = None,
) -> None:
    """Record MCP-specific attributes on the current trace.

    ``target`` is the method's subject: a tool name for ``tools/call``, a
    prompt name for ``prompts/get``, or the upstream URI for
    ``resources/read``. ``method`` disambiguates which, so one attribute
    serves all three instead of one per kind.

    ``upstream_failed`` is the comma-joined aliases a list method's fan-out
    could not reach, set only when a fan-out was actually degraded.

    ``denied`` names the gateway-side policy that rejected the request
    (``'allowlist'``). The client-facing error is deliberately the same one an
    unconfigured target gets, so this attribute is what makes a policy
    rejection distinguishable from a missing target when a trace is read back.
    """
    properties = {
        'rb.gateway.mcp_method': method,
        'rb.gateway.mcp_alias': alias,
        'rb.gateway.mcp_target': target,
        'rb.gateway.mcp_error_code': str(error_code)
        if error_code is not None
        else None,
        'rb.gateway.mcp_upstream_failed': upstream_failed,
        'rb.gateway.mcp_denied': denied,
    }
    properties = {k: v for k, v in properties.items() if v is not None}
    if properties:
        _merge_association_properties(properties)


def set_a2a_attributes(
    method: str | None = None,
    agent: str | None = None,
    task_id: str | None = None,
    context_id: str | None = None,
    state: str | None = None,
    hops: int | None = None,
    denied: str | None = None,
    error_code: int | None = None,
    upstream_status: int | None = None,
) -> None:
    """Record A2A-specific attributes on the current trace.

    ``task_id`` is the task the request named, or the one the agent answered
    with. ``denied`` names the gateway-side check that refused the request
    (e.g. ``'hop_limit'``). ``error_code`` is the code of the JSON-RPC error
    the call was answered with, by the gateway or the agent.
    ``upstream_status`` is the HTTP status the agent answered with.
    """
    properties = {
        'rb.gateway.a2a_method': method,
        'rb.gateway.a2a_agent': agent,
        'rb.gateway.a2a_task_id': task_id,
        'rb.gateway.a2a_context_id': context_id,
        'rb.gateway.a2a_state': state,
        'rb.gateway.a2a_hops': str(hops) if hops is not None else None,
        'rb.gateway.a2a_denied': denied,
        'rb.gateway.a2a_error_code': str(error_code)
        if error_code is not None
        else None,
        'rb.gateway.a2a_upstream_status': str(upstream_status)
        if upstream_status is not None
        else None,
    }
    properties = {k: v for k, v in properties.items() if v is not None}
    if properties:
        _merge_association_properties(properties)


def ensure_endpoint_category(
    func: Callable[P, Awaitable[T]],
) -> Callable[P, Awaitable[T]]:
    """Ensure the workflow span always ends with ENDPOINT category.

    When errors occur during request processing (e.g., rate limit exceeded),
    the last set operation category (like LIMITING or AUTH) would remain on the
    workflow span. This decorator resets it to ENDPOINT in a finally block so
    the workflow span category is always correct regardless of errors.
    """

    @wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return await func(*args, **kwargs)
        finally:
            set_operation_category(OperationCategory.ENDPOINT)

    return wrapper
