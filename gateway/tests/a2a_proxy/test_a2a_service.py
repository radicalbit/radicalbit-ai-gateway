import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import Request
import pytest

from tests.common.a2a import (
    EVENTS_PROCESSOR,
    KEYS,
    PATH,
    PROJECT_UUID,
    InMemoryA2aTaskDAO,
    a2a_columns,
    a2a_events,
    gateway_config,
    rpc,
    send_params,
    task_result,
)

from radicalbit_ai_gateway.a2a_proxy.errors import A2aUpstreamError
from radicalbit_ai_gateway.a2a_proxy.upstream_client import (
    A2aUpstreamAnswer,
    A2aUpstreamClient,
    A2aUpstreamStream,
)
from radicalbit_ai_gateway.middleware.request_event_context import RequestEventContext
from radicalbit_ai_gateway.models.a2a_authorized_request import A2aAuthorizedRequest
from radicalbit_ai_gateway.models.project_entry import ProjectEntry
from radicalbit_ai_gateway.services.a2a_service import A2aService
from radicalbit_ai_gateway.utils.exceptions import (
    A2aError,
    AppError,
    InvalidApiKey,
    RequestRateLimitExceeded,
)

A2A_SERVICE = 'radicalbit_ai_gateway.services.a2a_service'
KEY = KEYS['key-workflow']
CONFIG = gateway_config()
[INDEXER] = [a for a in CONFIG.a2a_agents or [] if a.agent_id == 'indexer']


@pytest.fixture(autouse=True)
def recorded_events():
    """Collect the event dicts the service records, instead of the Celery
    buffer.
    """
    recorded: list[dict[str, Any]] = []
    with patch(f'{EVENTS_PROCESSOR}._events_buffer') as buffer:
        buffer.add.side_effect = recorded.append
        yield recorded


def _request(body: Any = None, headers: dict[str, str] | None = None) -> Request:
    """Build the POST the service reads: its body, headers and app state."""
    content = body if isinstance(body, bytes) else json.dumps(body).encode()

    async def receive() -> dict[str, Any]:
        return {'type': 'http.request', 'body': content, 'more_body': False}

    app = SimpleNamespace(
        state=SimpleNamespace(
            project_configs={'proj': ProjectEntry(uuid=PROJECT_UUID, config=CONFIG)}
        )
    )
    scope = {
        'type': 'http',
        'method': 'POST',
        'path': PATH,
        'query_string': b'',
        'headers': [
            (name.lower().encode(), value.encode())
            for name, value in (headers or {}).items()
        ],
        'app': app,
    }
    request = Request(scope, receive)
    RequestEventContext.get_or_create(request)
    return request


def _authorized(max_hops: int = 3) -> A2aAuthorizedRequest:
    return A2aAuthorizedRequest(
        request_uuid='request-uuid',
        project_name='proj',
        project_uuid=str(PROJECT_UUID),
        route_name='agents',
        route_key='proj/agents',
        key_details=KEY,
        agent=INDEXER,
        max_hops=max_hops,
    )


def _upstream(*payloads: Any) -> MagicMock:
    """Return an upstream client whose agent answers 200, observing
    ``payloads`` (the last one is the answer's).
    """
    upstream = MagicMock(spec_set=A2aUpstreamClient)

    async def send(*args: Any, on_payload: Any, **kwargs: Any) -> A2aUpstreamAnswer:
        for payload in payloads:
            await on_payload(payload)
        answer = payloads[-1] if payloads else None
        return A2aUpstreamAnswer(
            status_code=200,
            content=json.dumps(answer).encode(),
            media_type='application/json',
            headers={'a2a-version': '1.0'},
            payload=answer,
        )

    upstream.send = AsyncMock(side_effect=send)
    return upstream


def _service(
    upstream: MagicMock | None = None,
) -> tuple[A2aService, InMemoryA2aTaskDAO]:
    dao = InMemoryA2aTaskDAO()
    return A2aService(dao, upstream or _upstream()), dao


async def _dispatch(
    body: Any, upstream: MagicMock | None = None, **headers: str
) -> Any:
    service, _ = _service(upstream)
    return await service.dispatch(_request(body, headers), _authorized())


def _answer(result: dict[str, Any]) -> dict[str, Any]:
    return {'jsonrpc': '2.0', 'id': 1, 'result': result}


# ---------------------------------------------------------------------------
# dispatch
# ---------------------------------------------------------------------------


async def test_a_call_is_sent_to_the_agent_as_the_client_sent_it():
    upstream = _upstream()
    body = rpc('GetTask', {'id': 't1'})
    content = json.dumps(body).encode()

    await _dispatch(content, upstream)

    upstream.send.assert_awaited_once()
    assert upstream.send.await_args is not None
    args, kwargs = upstream.send.await_args
    assert args == (INDEXER, body)
    assert (kwargs['content'], kwargs['hops']) == (content, 1)


async def test_the_hop_count_sent_is_the_one_received_plus_one():
    upstream = _upstream()

    await _dispatch(rpc('GetTask', {'id': 't1'}), upstream, **{'X-RB-A2A-Hops': '2'})

    assert upstream.send.await_args is not None
    assert upstream.send.await_args.kwargs['hops'] == 3


async def test_an_answer_is_relayed_as_the_agent_sent_it():
    answer = _answer(task_result('TASK_STATE_WORKING'))

    result = await _dispatch(rpc('SendMessage', send_params()), _upstream(answer))

    assert (result.status_code, json.loads(result.content), result.headers) == (
        200,
        answer,
        {'a2a-version': '1.0'},
    )
    assert (result.payload, result.stream) == (None, None)


async def test_a_stream_is_relayed_with_the_sse_headers():
    upstream = MagicMock(spec_set=A2aUpstreamClient)

    async def chunks():
        yield b'data: {}\n\n'

    stream = A2aUpstreamStream(chunks(), 200, {'a2a-version': '1.0'}, [])
    upstream.send = AsyncMock(return_value=stream)

    result = await _dispatch(rpc('SendStreamingMessage', send_params()), upstream)

    assert result.stream is stream
    assert (result.media_type, result.headers) == (
        'text/event-stream',
        {'a2a-version': '1.0', 'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
    )


async def test_a_task_the_agent_answers_with_is_stored_under_the_caller():
    service, dao = _service(_upstream(_answer(task_result('TASK_STATE_WORKING'))))

    await service.dispatch(_request(rpc('SendMessage', send_params())), _authorized())

    [row] = dao.rows.values()
    assert (row.task_id, row.state, row.owner_key_uuid, row.hops) == (
        't1',
        'TASK_STATE_WORKING',
        _authorized().task_owner().key_uuid,
        1,
    )


@pytest.mark.parametrize(
    ('body', 'headers', 'expected'),
    [
        pytest.param(b'{not json', {}, (None, -32700, 'Parse error'), id='parse'),
        pytest.param(
            {'jsonrpc': '2.0', 'id': 4},
            {},
            (4, -32600, 'Invalid Request'),
            id='no-method',
        ),
        pytest.param(
            rpc('GetTask', {'id': 't1'}, rid=5),
            {'X-RB-A2A-Hops': '-1'},
            (5, -32600, 'Invalid X-RB-A2A-Hops header'),
            id='bad-hops',
        ),
        pytest.param(
            rpc('GetTask', {'id': 't1'}, rid=6),
            {'X-RB-A2A-Hops': '3'},
            (6, -32099, 'A2A hop limit exceeded (max_hops=3)'),
            id='hop-limit',
        ),
    ],
)
async def test_a_call_the_gateway_refuses_never_reaches_the_agent(
    body: Any, headers: dict[str, str], expected: tuple[Any, int, str]
):
    upstream = _upstream()

    result = await _dispatch(body, upstream, **headers)

    request_id, code, message = expected
    assert result.payload == {
        'jsonrpc': '2.0',
        'id': request_id,
        'error': {'code': code, 'message': message},
    }
    upstream.send.assert_not_awaited()


async def test_an_upstream_error_is_answered_as_a_jsonrpc_error():
    upstream = MagicMock(spec_set=A2aUpstreamClient)
    upstream.send = AsyncMock(
        side_effect=A2aUpstreamError('indexer', "Upstream agent 'indexer' unreachable")
    )

    result = await _dispatch(rpc('GetTask', {'id': 't1'}, rid=8), upstream)

    assert result.payload == {
        'jsonrpc': '2.0',
        'id': 8,
        'error': {'code': -32603, 'message': "Upstream agent 'indexer' unreachable"},
    }


async def test_an_agents_jsonrpc_error_is_reported_to_the_request_event():
    answer = {'jsonrpc': '2.0', 'id': 1, 'error': {'code': -32001, 'message': 'nope'}}
    request = _request(rpc('GetTask', {'id': 't1'}))
    service, _ = _service(_upstream(answer))

    await service.dispatch(request, _authorized())

    ctx = RequestEventContext.get(request)
    assert ctx is not None
    assert (ctx.error_type, ctx.error_code) == ('a2a_jsonrpc_error', '-32001')


async def test_an_invocation_carries_the_request_envelope(
    recorded_events: list[dict[str, Any]],
):
    await _dispatch(rpc('GetTask', {'id': 't1'}))

    [event] = a2a_events(recorded_events)
    assert {k: event[k.upper()] for k in _authorized().event_envelope()} == (
        _authorized().event_envelope()
    )


async def test_an_invocation_records_what_the_call_did(
    recorded_events: list[dict[str, Any]],
):
    await _dispatch(
        rpc('SendMessage', send_params()),
        _upstream(_answer(task_result('TASK_STATE_WORKING'))),
    )

    [event] = a2a_events(recorded_events)
    assert a2a_columns(event) == {
        'method': 'SendMessage',
        'agent': 'indexer',
        'task_id': 't1',
        'context_id': 'c1',
        'state': 'TASK_STATE_WORKING',
        'hops': 1,
        'denied': '',
    }


async def test_recording_never_fails_the_call():
    with patch(f'{A2A_SERVICE}.emit_event', side_effect=RuntimeError('buffer down')):
        result = await _dispatch(
            rpc('SendMessage', send_params()),
            _upstream(_answer(task_result('TASK_STATE_WORKING'))),
        )

    assert result.status_code == 200


# ---------------------------------------------------------------------------
# refuse
# ---------------------------------------------------------------------------


async def _refuse(error: AppError, body: Any = None, agent_id: str = 'indexer') -> Any:
    service, _ = _service()
    request = _request(body or rpc('GetTask', {'id': 't1'}, rid='r1'))
    ctx = RequestEventContext.get_or_create(request)
    ctx.api_key_uuid = KEY.api_key_uuid
    ctx.api_key_name = KEY.api_key_name
    return await service.refuse(
        request,
        error,
        request_uuid='request-uuid',
        project_name='proj',
        route_name='agents',
        agent_id=agent_id,
    )


async def test_a_refusal_is_a_jsonrpc_error_with_the_requests_id():
    result = await _refuse(A2aError('Not here', 404, code='a2a_route_not_found'))

    assert (result.status_code, result.payload) == (
        200,
        {
            'jsonrpc': '2.0',
            'id': 'r1',
            'error': {'code': -32600, 'message': 'Not here'},
        },
    )


@pytest.mark.parametrize(
    ('error', 'denied'),
    [
        pytest.param(InvalidApiKey('Invalid API key'), 'unauthenticated', id='key'),
        pytest.param(
            A2aError('Not bound', 403, code='a2a_key_not_bound'),
            'not_member',
            id='binding',
        ),
        pytest.param(
            RequestRateLimitExceeded('Slow down'), 'limit_exceeded', id='rate'
        ),
        pytest.param(
            A2aError('Not here', 404, code='a2a_agent_not_found'), 'invalid', id='agent'
        ),
    ],
)
async def test_a_refusal_records_the_check_that_refused_it(
    recorded_events: list[dict[str, Any]], error: AppError, denied: str
):
    await _refuse(error)

    [event] = a2a_events(recorded_events)
    assert a2a_columns(event)['denied'] == denied


async def test_a_refusal_records_the_task_the_call_named(
    recorded_events: list[dict[str, Any]],
):
    await _refuse(InvalidApiKey('Invalid API key'))

    [event] = a2a_events(recorded_events)
    assert (a2a_columns(event)['method'], a2a_columns(event)['task_id']) == (
        'GetTask',
        't1',
    )


async def test_a_refusal_for_an_agent_the_route_lacks_records_no_agent_id(
    recorded_events: list[dict[str, Any]],
):
    await _refuse(
        A2aError('Not here', 404, code='a2a_agent_not_found'), agent_id='nope'
    )

    [event] = a2a_events(recorded_events)
    assert a2a_columns(event)['agent'] == ''


# ---------------------------------------------------------------------------
# open, authorized and the route's agents
# ---------------------------------------------------------------------------


def test_open_attributes_the_request_to_its_route_and_project():
    service, _ = _service()
    request = _request()

    project_uuid = service.open(request, 'proj', 'agents', 'request-uuid')

    ctx = RequestEventContext.get(request)
    assert ctx is not None
    assert (project_uuid, ctx.project_uuid, ctx.project_name, ctx.route_name) == (
        str(PROJECT_UUID),
        str(PROJECT_UUID),
        'proj',
        'agents',
    )


@pytest.mark.parametrize(
    ('max_hops', 'expected'), [pytest.param(None, 3, id='default'), (5, 5)]
)
def test_authorized_carries_the_agent_and_the_routes_hop_limit(
    max_hops: int | None, expected: int
):
    service, _ = _service()

    authorized = service.authorized(
        _request(),
        request_uuid='request-uuid',
        project_name='proj',
        route_name='agents',
        agent_id='indexer',
        key_details=KEY,
        max_hops=max_hops,
    )

    assert (authorized.agent, authorized.max_hops) == (INDEXER, expected)


@pytest.mark.parametrize(
    ('route_name', 'agent_id', 'code'),
    [
        pytest.param('agents', 'nope', 'a2a_agent_not_found', id='unknown-agent'),
        pytest.param('other', 'indexer', 'a2a_agent_not_found', id='other-route'),
        pytest.param('bare', 'indexer', 'a2a_route_not_found', id='no-agents'),
    ],
)
def test_an_agent_the_route_does_not_expose_is_404(
    route_name: str, agent_id: str, code: str
):
    service, _ = _service()

    with pytest.raises(A2aError) as raised:
        service.route_agent(_request(), 'proj', route_name, agent_id)

    assert (raised.value.status_code, raised.value.code) == (404, code)
