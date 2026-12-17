"""What an A2A call records: its A2A_INVOCATION event, the A2A_TASK_STATUS_CHANGE
event of each task state change it observes, and its REQUEST event.
"""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch
import uuid

import httpx
import pytest
from typing_extensions import override

from tests.common.a2a import (
    COMPLETED,
    EVENTS_PROCESSOR,
    INPUT_REQUIRED,
    KEYS,
    OTHER,
    PATH,
    PROJECT_UUID,
    SUBMITTED,
    WORKFLOW,
    WORKING,
    GatedStream,
    Gateway,
    a2a_columns,
    a2a_events,
    agent_answering,
    call_asgi_streaming,
    journey,
    leave_mid_stream,
    rpc,
    send_params,
    sse_frame,
    sse_gateway,
    status_events,
    status_update,
    store_waiting_task,
    streaming_gateway,
    task_result,
)

from radicalbit_ai_gateway.models.event_payload import RequestEventPayload
from radicalbit_ai_gateway.models.request_event_type import RequestStatus, RequestType

EMIT_REQUEST = (
    'radicalbit_ai_gateway.middleware.request_event_middleware.emit_request_event'
)


@pytest.fixture(autouse=True)
def recorded_events():
    """Collect what these requests record, and keep it off the Celery buffer."""
    recorded: list[dict[str, Any]] = []
    with patch(f'{EVENTS_PROCESSOR}._events_buffer') as buffer:
        buffer.add.side_effect = recorded.append
        yield recorded


@pytest.fixture
async def gw() -> AsyncIterator[Gateway]:
    gateway = Gateway()
    async with gateway.client:
        yield gateway


def _invocation(recorded: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the A2A columns of the single A2A_INVOCATION recorded."""
    [event] = a2a_events(recorded)
    return a2a_columns(event)


# ---------------------------------------------------------------------------
# A2A_INVOCATION
# ---------------------------------------------------------------------------


async def test_a_call_records_one_invocation_of_what_it_did(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    task_id = await gw.create_task()

    assert _invocation(recorded_events) == {
        'method': 'SendMessage',
        'agent': 'indexer',
        'task_id': task_id,  # the agent's: the call named none
        'context_id': gw.fake.tasks[task_id]['contextId'],
        'state': WORKING,
        'hops': 1,
        'denied': '',
    }


async def test_an_invocation_is_recorded_under_the_callers_identity(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    await gw.create_task()

    [event] = a2a_events(recorded_events)
    key = KEYS['key-workflow']
    assert {
        name: event[name]
        for name in (
            'API_KEY_UUID',
            'API_KEY_NAME',
            'GROUP_UUID',
            'ROUTE_NAME',
            'PROJECT_UUID',
            'PROJECT_NAME',
            'VALUE',
        )
    } == {
        'API_KEY_UUID': key.api_key_uuid,
        'API_KEY_NAME': key.api_key_name,
        'GROUP_UUID': key.group_uuid,
        'ROUTE_NAME': 'agents',
        'PROJECT_UUID': str(PROJECT_UUID),
        'PROJECT_NAME': 'proj',
        'VALUE': 1.0,
    }
    uuid.UUID(event['REQUEST_UUID'])


async def test_a_continuation_records_the_task_it_named(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    task_id = await gw.create_task()
    recorded_events.clear()

    await gw.rpc('SendMessage', send_params(task_id))

    invocation = _invocation(recorded_events)
    assert (invocation['task_id'], invocation['state']) == (task_id, COMPLETED)


async def test_a_call_without_a_task_records_none(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    await gw.create_task()
    recorded_events.clear()

    await gw.rpc('ListTasks', {})

    invocation = _invocation(recorded_events)
    assert (invocation['method'], invocation['task_id'], invocation['state']) == (
        'ListTasks',
        '',
        '',
    )


async def test_a_call_on_another_keys_task_is_recorded_under_the_caller(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    task_id = await gw.create_task()
    recorded_events.clear()

    await gw.rpc('GetTask', {'id': task_id}, OTHER)

    [event] = a2a_events(recorded_events)
    assert event['API_KEY_UUID'] == KEYS['key-other'].api_key_uuid
    assert a2a_columns(event) == {
        'method': 'GetTask',
        'agent': 'indexer',
        'task_id': task_id,
        'context_id': gw.fake.tasks[task_id]['contextId'],
        'state': WORKING,
        'hops': 1,
        'denied': '',
    }


@pytest.mark.parametrize(
    ('call', 'denied', 'hops'),
    [
        pytest.param(
            {'headers': {**WORKFLOW, 'X-RB-A2A-Hops': '3'}}, 'hop_limit', 4, id='hops'
        ),
        pytest.param(
            {'headers': {**WORKFLOW, 'X-RB-A2A-Hops': 'x'}}, 'invalid', 0, id='header'
        ),
        pytest.param({'agent': 'ghost'}, 'upstream_unreachable', 1, id='unreachable'),
    ],
)
async def test_a_refused_call_records_why(
    gw: Gateway,
    recorded_events: list[dict[str, Any]],
    call: dict[str, Any],
    denied: str,
    hops: int,
):
    await gw.rpc('SendMessage', send_params(), **call)

    invocation = _invocation(recorded_events)
    assert (invocation['method'], invocation['denied'], invocation['hops']) == (
        'SendMessage',
        denied,
        hops,
    )


async def test_a_malformed_call_records_an_invalid_one(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    await gw.client.post(
        PATH,
        content=b'{not json',
        headers={**WORKFLOW, 'Content-Type': 'application/json'},
    )

    invocation = _invocation(recorded_events)
    assert (invocation['method'], invocation['denied']) == ('', 'invalid')


async def test_a_key_not_bound_to_the_route_records_a_refusal(
    recorded_events: list[dict[str, Any]],
):
    gateway = Gateway(key_bound=False)
    async with gateway.client:
        await gateway.rpc('GetTask', {'id': 'some-task'})

    [event] = a2a_events(recorded_events)
    assert (event['API_KEY_UUID'], event['PROJECT_UUID'], event['ROUTE_NAME']) == (
        KEYS['key-workflow'].api_key_uuid,
        str(PROJECT_UUID),
        'agents',
    )
    assert a2a_columns(event) == {
        'method': 'GetTask',
        'agent': 'indexer',
        'task_id': 'some-task',
        'context_id': '',
        'state': '',
        'hops': 0,
        'denied': 'not_member',
    }


@patch('radicalbit_ai_gateway.limiting.limits.emit_event', autospec=True)
async def test_a_rate_limited_call_records_a_refusal(
    mock_emit_event, recorded_events: list[dict[str, Any]]
):
    gateway = Gateway(
        agents_route={'rate_limiting': {'max_requests': 1, 'window_size': '1 minute'}}
    )
    async with gateway.client:
        await gateway.rpc('ListTasks', {})
        recorded_events.clear()
        await gateway.rpc('ListTasks', {})

    assert _invocation(recorded_events)['denied'] == 'limit_exceeded'


async def test_an_unknown_agent_records_a_refusal_without_its_agent_id(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    await gw.rpc('SendMessage', send_params(), agent='made-up')

    invocation = _invocation(recorded_events)
    assert (invocation['agent'], invocation['denied']) == ('', 'invalid')


@pytest.mark.parametrize(
    ('path', 'headers'),
    [
        # No key: the event would credit no one.
        pytest.param(PATH, {}, id='unauthenticated'),
        pytest.param(PATH, {'Authorization': 'Bearer nope'}, id='bad-key'),
        # A route the caller made up.
        pytest.param('/proj/nope/a2a/agents/indexer', WORKFLOW, id='unknown-route'),
    ],
)
async def test_a_refusal_with_no_known_caller_or_route_records_nothing(
    gw: Gateway,
    recorded_events: list[dict[str, Any]],
    path: str,
    headers: dict[str, str],
):
    res = await gw.client.post(
        path, json=rpc('SendMessage', send_params()), headers=headers
    )

    assert 'error' in res.json()
    assert a2a_events(recorded_events) == []


async def test_a_stream_records_its_invocation_once_it_ends(
    recorded_events: list[dict[str, Any]],
):
    gate = asyncio.Event()
    gateway = streaming_gateway(GatedStream(gate))
    recorded_mid_stream: list[int] = []

    def on_chunk() -> None:
        if not gate.is_set():
            recorded_mid_stream.append(len(a2a_events(recorded_events)))
            gate.set()

    await call_asgi_streaming(gateway.app, on_chunk)

    assert recorded_mid_stream == [0]
    assert len(a2a_events(recorded_events)) == 1


async def test_a_stream_records_the_last_state_it_reported(
    recorded_events: list[dict[str, Any]],
):
    gate = asyncio.Event()
    gate.set()

    await call_asgi_streaming(streaming_gateway(GatedStream(gate)).app, lambda: None)

    assert _invocation(recorded_events) == {
        'method': 'SendStreamingMessage',
        'agent': 'indexer',
        'task_id': 't1',
        'context_id': 'c1',
        'state': COMPLETED,
        'hops': 1,
        'denied': '',
    }


async def test_a_stream_the_client_leaves_is_still_recorded(
    recorded_events: list[dict[str, Any]],
):
    stream = GatedStream(asyncio.Event())  # never ends

    await leave_mid_stream(streaming_gateway(stream).app)

    assert _invocation(recorded_events)['state'] == WORKING


# ---------------------------------------------------------------------------
# Task journey: A2A_TASK_STATUS_CHANGE
# ---------------------------------------------------------------------------


async def test_a_stream_records_each_state_change_of_the_task(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    async with gw.client.stream(
        'POST',
        PATH,
        json=rpc('SendStreamingMessage', send_params()),
        headers=WORKFLOW,
    ) as res:
        await res.aread()
    [task_id] = gw.fake.tasks

    method = 'SendStreamingMessage'
    assert journey(recorded_events) == [
        (task_id, SUBMITTED, method),  # first seen: no state stored before
        (task_id, WORKING, method),
        (task_id, INPUT_REQUIRED, method),  # the artifact update has no state
    ]


async def test_the_state_changes_of_a_stream_are_recorded_in_order(
    recorded_events: list[dict[str, Any]],
):
    gateway = Gateway()
    async with (
        gateway.client,
        gateway.client.stream(
            'POST',
            PATH,
            json=rpc('SendStreamingMessage', send_params()),
            headers=WORKFLOW,
        ) as res,
    ):
        await res.aread()

    times = [e['TIMESTAMP'] for e in status_events(recorded_events)]
    assert times == sorted(times)


async def test_a_state_change_is_recorded_under_the_call(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    task_id = await gw.create_task()

    [event] = status_events(recorded_events)
    assert (
        event['A2A_CONTEXT_ID'],
        event['A2A_AGENT'],
        event['A2A_HOPS'],
        event['API_KEY_UUID'],
    ) == (
        gw.fake.tasks[task_id]['contextId'],
        'indexer',
        1,
        KEYS['key-workflow'].api_key_uuid,
    )


async def test_a_streamed_state_change_is_recorded_as_it_arrives(
    recorded_events: list[dict[str, Any]],
):
    recorded_mid_stream: list[list[tuple[str, str, str]]] = []

    class Probe(httpx.AsyncByteStream):
        """Looks at the recorded events before sending its second event."""

        @override
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield sse_frame(1, status_update('t1', 'c1', WORKING))
            recorded_mid_stream.append(journey(recorded_events))
            yield sse_frame(1, status_update('t1', 'c1', COMPLETED))

    gateway = streaming_gateway(Probe())
    async with gateway.client:
        await gateway.rpc('SendStreamingMessage', send_params())

    assert recorded_mid_stream == [[('t1', WORKING, 'SendStreamingMessage')]]


async def test_a_state_a_stream_repeats_is_recorded_once(
    recorded_events: list[dict[str, Any]],
):
    gateway = sse_gateway(
        task_result(WORKING),
        status_update('t1', 'c1', WORKING),
        {'artifactUpdate': {'taskId': 't1', 'contextId': 'c1', 'artifact': {}}},
        status_update('t1', 'c1', WORKING),
        status_update('t1', 'c1', COMPLETED),
        task_result(COMPLETED),
    )
    async with gateway.client:
        await gateway.rpc('SendStreamingMessage', send_params())

    method = 'SendStreamingMessage'
    assert journey(recorded_events) == [
        ('t1', WORKING, method),
        ('t1', COMPLETED, method),
    ]


async def test_answers_record_a_change_from_the_stored_state_only(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    task_id = await gw.create_task()
    await gw.rpc('GetTask', {'id': task_id})  # still WORKING: nothing new
    await gw.rpc('SendMessage', send_params(task_id))
    await gw.rpc('GetTask', {'id': task_id}, OTHER)  # still COMPLETED

    assert journey(recorded_events) == [
        (task_id, WORKING, 'SendMessage'),
        (task_id, COMPLETED, 'SendMessage'),
    ]


async def test_the_callers_answer_ends_the_wait_when_it_reaches_the_gateway(
    recorded_events: list[dict[str, Any]],
):
    agent_called_at: list[datetime] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        agent_called_at.append(datetime.now(tz=UTC))
        await asyncio.sleep(0.05)  # the agent works on the answer
        body = {'jsonrpc': '2.0', 'id': 1, 'result': task_result(COMPLETED)}
        return httpx.Response(200, json=body)

    gateway = agent_answering(handler)
    await store_waiting_task(gateway)
    async with gateway.client:
        sent_at = datetime.now(tz=UTC)
        await gateway.rpc('SendMessage', send_params('t1'))

    # The agent reported no WORKING: the task worked from the answer's arrival.
    assert journey(recorded_events) == [
        ('t1', WORKING, 'SendMessage'),
        ('t1', COMPLETED, 'SendMessage'),
    ]
    working, completed = status_events(recorded_events)
    assert sent_at <= working['TIMESTAMP'] <= agent_called_at[0]
    assert completed['TIMESTAMP'] - working['TIMESTAMP'] >= timedelta(seconds=0.05)


async def test_a_resumed_stream_echoing_the_wait_records_working_once(
    recorded_events: list[dict[str, Any]],
):
    gateway = sse_gateway(
        task_result(INPUT_REQUIRED),  # the task as it was: no new wait
        status_update('t1', 'c1', WORKING),
        status_update('t1', 'c1', COMPLETED),
    )
    await store_waiting_task(gateway)
    async with gateway.client:
        sent_at = datetime.now(tz=UTC)
        await gateway.rpc('SendStreamingMessage', send_params('t1'))

    method = 'SendStreamingMessage'
    assert journey(recorded_events) == [
        ('t1', WORKING, method),
        ('t1', COMPLETED, method),
    ]
    working, _ = status_events(recorded_events)
    assert working['TIMESTAMP'] >= sent_at


@pytest.mark.parametrize(
    ('method', 'params'),
    [
        # The agent asks again: the wait goes on.
        pytest.param('SendMessage', send_params('t1'), id='asked-again'),
        # A poll of a task still waiting.
        pytest.param('GetTask', {'id': 't1'}, id='polled'),
    ],
)
async def test_a_task_still_waiting_records_nothing(
    recorded_events: list[dict[str, Any]], method: str, params: dict[str, Any]
):
    def handler(request: httpx.Request) -> httpx.Response:
        result = task_result(INPUT_REQUIRED)
        if method == 'GetTask':
            result = result['task']
        return httpx.Response(200, json={'jsonrpc': '2.0', 'id': 1, 'result': result})

    gateway = agent_answering(handler)
    await store_waiting_task(gateway)
    async with gateway.client:
        await gateway.rpc(method, params)

    assert status_events(recorded_events) == []


async def test_a_poll_that_finds_the_wait_over_records_it_when_observed(
    recorded_events: list[dict[str, Any]],
):
    def handler(request: httpx.Request) -> httpx.Response:
        result = task_result(WORKING)['task']
        return httpx.Response(200, json={'jsonrpc': '2.0', 'id': 1, 'result': result})

    gateway = agent_answering(handler)
    await store_waiting_task(gateway)
    async with gateway.client:
        await gateway.rpc('GetTask', {'id': 't1'})

    assert journey(recorded_events) == [('t1', WORKING, 'GetTask')]


@pytest.mark.parametrize(
    ('call', 'key_bound'),
    [
        pytest.param({'headers': {**WORKFLOW, 'X-RB-A2A-Hops': '3'}}, True, id='hops'),
        pytest.param({'agent': 'ghost'}, True, id='unreachable'),
        pytest.param({'agent': 'made-up'}, True, id='unknown-agent'),
        pytest.param({}, False, id='not-member'),
    ],
)
async def test_a_refused_call_records_no_task_status(
    recorded_events: list[dict[str, Any]], call: dict[str, Any], key_bound: bool
):
    gateway = Gateway(key_bound=key_bound)
    await store_waiting_task(gateway)
    async with gateway.client:
        res = await gateway.rpc('SendMessage', send_params('t1'), **call)

    assert 'error' in res.json()
    assert gateway.fake.calls == []
    assert status_events(recorded_events) == []


async def test_an_agents_error_records_no_task_status(
    gw: Gateway, recorded_events: list[dict[str, Any]]
):
    res = await gw.rpc('GetTask', {'id': 'unknown'})

    assert res.json()['error']['code'] == -32001
    assert status_events(recorded_events) == []


# ---------------------------------------------------------------------------
# REQUEST
# ---------------------------------------------------------------------------


async def _request_event(
    method: str, params: dict[str, Any], **rpc_args: Any
) -> RequestEventPayload:
    """Send one call through RequestEventMiddleware; return its REQUEST event."""
    gateway = Gateway(request_events=True)
    async with gateway.client:
        with patch(EMIT_REQUEST) as emit:
            res = await gateway.rpc(method, params, **rpc_args)
    assert res.status_code == 200
    payload = emit.call_args.args[0]
    assert isinstance(payload, RequestEventPayload)
    assert payload.request_type is RequestType.A2A
    return payload


async def test_a_forwarded_call_is_a_successful_request():
    payload = await _request_event('SendMessage', send_params())

    assert (payload.status, payload.http_status_code, payload.is_streaming) == (
        RequestStatus.SUCCESS,
        200,
        False,
    )


async def test_a_request_is_recorded_under_the_callers_identity():
    payload = await _request_event('SendMessage', send_params())

    assert (payload.api_key_uuid, payload.route_name) == (
        KEYS['key-workflow'].api_key_uuid,
        'agents',
    )


async def test_a_request_and_its_invocation_share_the_request_uuid(
    recorded_events: list[dict[str, Any]],
):
    payload = await _request_event('SendMessage', send_params())

    [event] = a2a_events(recorded_events)
    assert event['REQUEST_UUID'] == payload.request_uuid


@pytest.mark.parametrize(
    ('method', 'params', 'rpc_args', 'error_code'),
    [
        # Refused by the gateway.
        pytest.param(
            'GetTask',
            {'id': 't1'},
            {'headers': {**WORKFLOW, 'X-RB-A2A-Hops': '3'}},
            str(-32000),
            id='hop-limit',
        ),
        pytest.param(
            'SendMessage', send_params(), {'agent': 'ghost'}, str(-32603), id='down'
        ),
        pytest.param(
            'SendMessage',
            send_params(),
            {'headers': {'A2A-Version': '1.0'}},
            str(-32600),
            id='unauthenticated',
        ),
        # Forwarded, and answered with an error by the agent.
        pytest.param('NoSuchMethod', {}, {}, str(-32601), id='agent-error'),
    ],
)
async def test_a_jsonrpc_error_over_200_is_a_handled_error_request(
    method: str, params: dict[str, Any], rpc_args: dict[str, Any], error_code: str
):
    """As MCP's: the status code says success, the JSON-RPC error does not."""
    payload = await _request_event(method, params, **rpc_args)

    assert (
        payload.http_status_code,
        payload.status,
        payload.error_type,
        payload.error_code,
    ) == (200, RequestStatus.HANDLED_ERROR, 'a2a_jsonrpc_error', error_code)


async def test_an_unauthenticated_request_is_attributed_to_its_route():
    """Attributed before any check, as MCP's: the refusal names its route."""
    payload = await _request_event(
        'SendMessage', send_params(), headers={'A2A-Version': '1.0'}
    )

    assert (payload.route_name, payload.project_name) == ('agents', 'proj')


async def test_a_relayed_stream_is_a_streaming_request():
    payload = await _request_event('SendStreamingMessage', send_params())

    assert (payload.is_streaming, payload.status) == (True, RequestStatus.SUCCESS)


async def test_a_relayed_stream_records_its_last_state(
    recorded_events: list[dict[str, Any]],
):
    await _request_event('SendStreamingMessage', send_params())

    assert _invocation(recorded_events)['state'] == INPUT_REQUIRED
