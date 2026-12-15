"""Path matching and REQUEST event classification in RequestEventMiddleware.

The MCP proxy is mounted at the root with a dynamic path, so it cannot be a
literal in ``TRACKED_PATHS`` — these tests pin the predicate that stands in for
one against the routes it must not swallow. They also pin the two ways MCP
differs from the ``/v1/*`` endpoints: a 202 notification is not an event, and a
JSON-RPC error arrives over HTTP 200 rather than a 4xx. The A2A JSON-RPC
POST is counted the same way; the other A2A endpoints are not.
"""

from typing import Any
from unittest.mock import patch
import uuid

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from radicalbit_ai_gateway.middleware.request_event_context import RequestEventContext
from radicalbit_ai_gateway.middleware.request_event_middleware import (
    RequestEventMiddleware,
)
from radicalbit_ai_gateway.models.request_event_type import RequestStatus, RequestType
from radicalbit_ai_gateway.utils.exceptions import unhandled_exception_handler
from radicalbit_ai_gateway.utils.request_context import get_current_request_tags

EMIT = 'radicalbit_ai_gateway.middleware.request_event_middleware.emit_request_event'


def _scope(path: str, method: str = 'POST') -> dict[str, Any]:
    return {'type': 'http', 'path': path, 'method': method}


MCP_ROUTE = '/{project_name}/{route_name}/mcp'
A2A_ROUTE = '/{project_name}/{route_name}/a2a/agents/{agent_id}'


@pytest.mark.parametrize(
    ('path', 'method', 'expected'),
    [
        pytest.param('/proj/my-route/mcp', 'POST', True, id='proxy-path'),
        pytest.param('/a/b/mcp', 'POST', True, id='short-segments'),
        pytest.param('/proj/route-with-dashes/mcp', 'POST', True, id='dashed-route'),
        pytest.param(
            '/public/api/v1/projects/mcp', 'POST', False, id='management-api-5-segments'
        ),
        pytest.param('/proj/my-route/mcp/extra', 'POST', False, id='deeper-than-route'),
        pytest.param('/mcp', 'POST', False, id='1-segment'),
        pytest.param('/proj/mcp', 'POST', False, id='2-segments'),
        pytest.param('/proj/my-route/mcpx', 'POST', False, id='near-miss'),
        pytest.param('/proj/my-route/tools', 'POST', False, id='not-mcp-leaf'),
        pytest.param('/v1/chat/completions', 'POST', False, id='3-segments-not-mcp'),
        pytest.param('', 'POST', False, id='empty'),
        # POST only: the SPA catch-all serves GET on arbitrary paths.
        pytest.param('/proj/my-route/mcp', 'GET', False, id='get'),
        pytest.param('/proj/my-route/mcp', 'DELETE', False, id='delete'),
        pytest.param('/proj/my-route/mcp', 'PUT', False, id='put'),
        pytest.param('/proj/my-route/mcp', 'OPTIONS', False, id='options'),
    ],
)
def test_is_mcp_request(path, method, expected):
    assert RequestEventMiddleware.is_mcp_request(_scope(path, method)) is expected


def _app(
    path: str,
    *,
    status_code: int = 200,
    error: str | None = None,
    method: str = 'POST',
) -> TestClient:
    """Build a one-route app behind the middleware.

    ``error`` populates the request event context the way an exception handler
    or ``McpService._record_error_outcome`` would, without a 4xx response.
    """

    async def endpoint(request):
        if error is not None:
            ctx = RequestEventContext.get_or_create(request)
            ctx.error_type = error
            ctx.error_code = '-32602'
        # echo what the middleware stamped so the test can assert on it
        return JSONResponse(
            {'request_uuid': getattr(request.state, 'request_uuid', None)},
            status_code=status_code,
        )

    app = Starlette(routes=[Route(path, endpoint, methods=[method])])
    app.add_middleware(RequestEventMiddleware)
    return TestClient(app)


@pytest.mark.parametrize(
    ('route', 'url', 'request_type'),
    [
        pytest.param(MCP_ROUTE, '/proj/my-route/mcp', RequestType.MCP, id='mcp'),
        pytest.param(
            A2A_ROUTE, '/proj/my-route/a2a/agents/indexer', RequestType.A2A, id='a2a'
        ),
        pytest.param(
            '/v1/chat/completions',
            '/v1/chat/completions',
            RequestType.CHAT_COMPLETIONS,
            id='tracked-path',
        ),
    ],
)
def test_requests_are_stamped_and_emit_an_event(route, url, request_type):
    with patch(EMIT) as emit:
        body = _app(route).post(url).json()

    assert uuid.UUID(body['request_uuid']).version == 4
    payload = emit.call_args.args[0]
    assert payload.request_type is request_type
    assert payload.request_uuid == body['request_uuid']


def test_an_mcp_notification_emits_no_event():
    """202 means a JSON-RPC notification: no id, no body, nothing to bill."""
    with patch(EMIT) as emit:
        response = _app(MCP_ROUTE, status_code=202).post('/proj/my-route/mcp')

    assert response.status_code == 202
    emit.assert_not_called()


@pytest.mark.parametrize(
    ('route', 'url', 'error'),
    [
        pytest.param(MCP_ROUTE, '/proj/my-route/mcp', 'mcp_jsonrpc_error', id='mcp'),
        pytest.param(
            A2A_ROUTE,
            '/proj/my-route/a2a/agents/indexer',
            'a2a_jsonrpc_error',
            id='a2a',
        ),
    ],
)
def test_a_jsonrpc_error_over_200_is_a_handled_error(route, url, error):
    """The status code says success; only the error context says otherwise."""
    with patch(EMIT) as emit:
        _app(route, error=error).post(url)

    payload = emit.call_args.args[0]
    assert payload.http_status_code == 200
    assert payload.status is RequestStatus.HANDLED_ERROR
    assert payload.error_code == '-32602'


@pytest.mark.parametrize(
    ('route', 'url', 'error'),
    [
        pytest.param(MCP_ROUTE, '/proj/my-route/mcp', None, id='successful-mcp-call'),
        pytest.param(
            A2A_ROUTE,
            '/proj/my-route/a2a/agents/indexer',
            None,
            id='successful-a2a-call',
        ),
        # The MCP downgrade must not widen to the /v1/* endpoints.
        pytest.param(
            '/v1/chat/completions',
            '/v1/chat/completions',
            'SomeError',
            id='error-context-on-2xx-llm-call',
        ),
    ],
)
def test_a_2xx_call_is_a_success(route, url, error):
    with patch(EMIT) as emit:
        _app(route, error=error).post(url)

    assert emit.call_args.args[0].status is RequestStatus.SUCCESS


def test_untracked_paths_are_left_alone():
    with patch(EMIT) as emit:
        body = _app('/public/api/v1/keys').post('/public/api/v1/keys').json()

    assert body['request_uuid'] is None
    emit.assert_not_called()


@pytest.mark.parametrize(
    ('path', 'expected'),
    [
        pytest.param('/proj/r/a2a/agents', True, id='catalog'),
        pytest.param('/proj/r/a2a/agents/indexer', True, id='agent'),
        pytest.param('/proj/r/a2a/tasks', True, id='tasks'),
        pytest.param('/proj/r/a2a', False, id='3-segments'),
        pytest.param('/proj/r/mcp', False, id='mcp'),
        pytest.param('/public/api/v1/a2a', False, id='management-api'),
    ],
)
def test_is_a2a_request(path, expected):
    assert RequestEventMiddleware.is_a2a_request(_scope(path)) is expected


@pytest.mark.parametrize(
    ('path', 'method', 'expected'),
    [
        pytest.param('/proj/r/a2a/agents/indexer', 'POST', True, id='json-rpc'),
        pytest.param('/proj/r/a2a/agents/indexer', 'GET', False, id='get'),
        pytest.param('/proj/r/a2a/agents', 'POST', False, id='catalog'),
        pytest.param('/proj/r/a2a/tasks/x', 'POST', False, id='not-agents'),
        pytest.param(
            '/proj/r/a2a/agents/indexer/.well-known/agent-card.json',
            'POST',
            False,
            id='card',
        ),
        pytest.param('/proj/r/mcp/agents/indexer', 'POST', False, id='mcp'),
    ],
)
def test_is_a2a_rpc_request(path, method, expected):
    assert RequestEventMiddleware.is_a2a_rpc_request(_scope(path, method)) is expected


@pytest.mark.parametrize(
    ('route', 'url'),
    [
        pytest.param('/{p}/{r}/a2a/agents', '/proj/r/a2a/agents', id='catalog'),
        pytest.param('/{p}/{r}/a2a/tasks', '/proj/r/a2a/tasks', id='tasks'),
    ],
)
def test_other_a2a_requests_are_stamped_and_emit_no_event(route, url):
    """Only the JSON-RPC POST is counted: the GETs carry only a request_uuid."""
    with patch(EMIT) as emit:
        body = _app(route, method='GET').get(url).json()

    assert uuid.UUID(body['request_uuid']).version == 4
    emit.assert_not_called()


def test_each_mcp_request_gets_its_own_request_uuid():
    client = _app(MCP_ROUTE)

    with patch(EMIT):
        first = client.post('/proj/my-route/mcp').json()['request_uuid']
        second = client.post('/proj/my-route/mcp').json()['request_uuid']

    assert first != second


def _tags_app(path: str) -> TestClient:
    """One-route app that echoes what the middleware resolved from X-RB-Tags.

    Reports both the request context and the ContextVar, since ``event`` rows
    reach the tags through the latter (``emit_event`` never sees the request).
    """

    async def endpoint(request):
        ctx = RequestEventContext.get_or_create(request)
        return JSONResponse(
            {
                'ctx_tags': list(ctx.tags),
                'contextvar_tags': list(get_current_request_tags()),
            }
        )

    app = Starlette(routes=[Route(path, endpoint, methods=['POST'])])
    app.add_middleware(RequestEventMiddleware)
    return TestClient(app)


# Imported from the middleware so this file cannot drift from it.
ALL_TAGGABLE_PATHS = sorted(RequestEventMiddleware.TRACKED_PATHS)


@pytest.mark.parametrize('path', ALL_TAGGABLE_PATHS)
def test_tags_are_parsed_on_every_tracked_path(path):
    """Validation lives in the middleware precisely so it is uniform."""
    with patch(EMIT) as emit:
        body = _tags_app(path).post(
            path, headers={'X-RB-Tags': 'cost_center=retail,env=prod'}
        )

    assert body.json()['ctx_tags'] == ['cost_center=retail', 'env=prod']
    assert emit.call_args.args[0].tags == ['cost_center=retail', 'env=prod']


def test_tags_are_parsed_on_the_mcp_path():
    with patch(EMIT) as emit:
        _tags_app(MCP_ROUTE).post(
            '/proj/my-route/mcp', headers={'X-RB-Tags': 'env=prod'}
        )

    assert emit.call_args.args[0].tags == ['env=prod']


def test_repeated_tags_headers_are_combined():
    """headers.get() would silently drop all but the first X-RB-Tags line."""
    body = (
        _tags_app('/v1/chat/completions')
        .post(
            '/v1/chat/completions',
            headers=[('X-RB-Tags', 'env=prod'), ('X-RB-Tags', 'app=x')],
        )
        .json()
    )
    assert body['ctx_tags'] == ['app=x', 'env=prod']


def test_the_contextvar_does_not_leak_between_requests():
    client = _tags_app('/v1/chat/completions')
    client.post('/v1/chat/completions', headers={'X-RB-Tags': 'env=prod'})
    body = client.post('/v1/chat/completions').json()
    assert body['contextvar_tags'] == []


def test_no_header_means_no_tags_and_no_error():
    with patch(EMIT) as emit:
        response = _tags_app('/v1/chat/completions').post('/v1/chat/completions')

    assert response.status_code == 200
    assert response.json()['ctx_tags'] == []
    assert emit.call_args.args[0].tags == []


@pytest.mark.parametrize('path', ALL_TAGGABLE_PATHS)
def test_a_malformed_header_is_rejected_uniformly(path):
    with patch(EMIT):
        response = _tags_app(path).post(path, headers={'X-RB-Tags': 'broken'})

    assert response.status_code == 400
    error = response.json()['error']
    assert error['type'] == 'gateway_error'
    assert error['code'] == 'tags_header_invalid'
    assert 'broken' in error['message']


def test_an_oversized_header_is_rejected():
    with patch(EMIT):
        response = _tags_app('/v1/chat/completions').post(
            '/v1/chat/completions', headers={'X-RB-Tags': 'a=1,' * 2000}
        )

    assert response.status_code == 400
    assert response.json()['error']['code'] == 'tags_header_too_large'


def test_a_rejected_request_still_emits_a_request_event():
    """A 400 from the middleware must not become a hole in request_event."""
    with patch(EMIT) as emit:
        _tags_app('/v1/chat/completions').post(
            '/v1/chat/completions', headers={'X-RB-Tags': 'broken'}
        )

    payload = emit.call_args.args[0]
    assert payload.http_status_code == 400
    assert payload.status is RequestStatus.HANDLED_ERROR
    assert payload.error_code == 'tags_header_invalid'


def test_a_rejected_request_never_reaches_the_endpoint():
    reached = []

    async def endpoint(request):
        reached.append(True)
        return JSONResponse({})

    app = Starlette(
        routes=[Route('/v1/chat/completions', endpoint, methods=['POST'])],
    )
    app.add_middleware(RequestEventMiddleware)

    with patch(EMIT):
        response = TestClient(app).post(
            '/v1/chat/completions', headers={'X-RB-Tags': 'broken'}
        )

    assert response.status_code == 400
    assert reached == []


def test_untracked_paths_do_not_validate_tags():
    """The middleware only guards the proxied endpoints."""

    async def endpoint(request):
        return JSONResponse({'ok': True})

    app = Starlette(routes=[Route('/health', endpoint, methods=['POST'])])
    app.add_middleware(RequestEventMiddleware)

    response = TestClient(app).post('/health', headers={'X-RB-Tags': 'broken'})
    assert response.status_code == 200


class UpstreamTimeoutError(Exception):
    pass


def test_an_escaping_exception_stores_its_class_name_never_its_message(caplog):
    """The message can carry request content or secrets: log it, never store it."""
    secret = 'user prompt: my password is hunter2'

    async def endpoint(request):
        raise UpstreamTimeoutError(secret)

    app = Starlette(routes=[Route('/v1/chat/completions', endpoint, methods=['POST'])])
    app.add_middleware(RequestEventMiddleware)
    # As in server.py: the catch-all handler is what logs the message.
    app.add_exception_handler(Exception, unhandled_exception_handler)

    with patch(EMIT) as emit, caplog.at_level('ERROR'):
        TestClient(app, raise_server_exceptions=False).post('/v1/chat/completions')

    payload = emit.call_args.args[0]
    assert payload.status is RequestStatus.UNHANDLED_ERROR
    assert payload.error_type == 'UpstreamTimeoutError'
    assert payload.error_code == 'upstream_timeout_error'
    assert secret not in payload.model_dump_json()
    assert caplog.text.count(secret) == 1
