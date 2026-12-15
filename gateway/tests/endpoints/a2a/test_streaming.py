"""A2A SSE relay: an agent's stream reaches the client as it arrives, and the
task states it reports are stored.
"""

import asyncio
import json
from typing import Any
from unittest.mock import patch

import pytest

from tests.common.a2a import (
    COMPLETED,
    EVENTS_PROCESSOR,
    INPUT_REQUIRED,
    PATH,
    WORKFLOW,
    WORKING,
    GatedStream,
    Gateway,
    call_asgi_streaming,
    leave_mid_stream,
    rpc,
    send_params,
    streaming_gateway,
)

from radicalbit_ai_gateway.a2a_proxy.sse import SseDataParser


@pytest.fixture(autouse=True)
def recorded_events():
    """Collect what these requests record, and keep it off the Celery buffer."""
    recorded: list[dict[str, Any]] = []
    with patch(f'{EVENTS_PROCESSOR}._events_buffer') as buffer:
        buffer.add.side_effect = recorded.append
        yield recorded


async def _stream(gateway: Gateway) -> tuple[str, bytes]:
    """Stream a SendStreamingMessage through ``gateway``; return the response's
    content type and body.
    """
    async with (
        gateway.client,
        gateway.client.stream(
            'POST',
            PATH,
            json=rpc('SendStreamingMessage', send_params()),
            headers=WORKFLOW,
        ) as res,
    ):
        return res.headers['content-type'], await res.aread()


def _results(raw: bytes) -> list[dict[str, Any]]:
    return [json.loads(data)['result'] for data in SseDataParser().feed(raw)]


async def test_a_stream_is_relayed_as_sse():
    content_type, _ = await _stream(Gateway())

    assert content_type.startswith('text/event-stream')


async def test_a_streams_events_are_relayed_in_order():
    _, raw = await _stream(Gateway())

    assert [next(iter(result)) for result in _results(raw)] == [
        'task',
        'statusUpdate',
        'artifactUpdate',
        'statusUpdate',
    ]


async def test_a_stream_stores_the_last_state_of_its_task():
    gateway = Gateway()
    _, raw = await _stream(gateway)

    task_id = _results(raw)[0]['task']['id']
    [row] = gateway.dao.rows.values()
    assert (row.task_id, row.state) == (task_id, INPUT_REQUIRED)


async def test_a_store_failure_does_not_cut_the_stream():
    gateway = Gateway()
    gateway.dao.fail_upserts = True

    _, raw = await _stream(gateway)

    assert len(_results(raw)) == 4


async def test_a_stream_is_not_buffered():
    gate = asyncio.Event()
    gateway = streaming_gateway(GatedStream(gate))

    # The gate opens once the first event reached the client: this would time
    # out if the gateway buffered the stream.
    chunks = await call_asgi_streaming(gateway.app, gate.set)

    assert WORKING.encode() in chunks[0]
    assert COMPLETED.encode() in b''.join(chunks[1:])


async def test_a_broken_upstream_ends_the_stream_with_an_error_event():
    gate = asyncio.Event()
    gateway = streaming_gateway(GatedStream(gate, fail=True))

    chunks = await call_asgi_streaming(gateway.app, gate.set)

    tail = b''.join(chunks[1:])
    assert tail.startswith(b'event: error\n')
    [data] = SseDataParser().feed(tail)
    assert json.loads(data) == {
        'jsonrpc': '2.0',
        'id': 1,
        'error': {
            'code': -32603,
            'message': "Upstream agent 'indexer' stream interrupted",
        },
    }


@pytest.mark.parametrize(
    ('fail', 'state'),
    [
        pytest.param(False, COMPLETED, id='ended'),
        pytest.param(True, WORKING, id='broken'),
    ],
)
async def test_a_stream_stores_the_last_state_it_reported(fail: bool, state: str):
    gate = asyncio.Event()
    gateway = streaming_gateway(GatedStream(gate, fail=fail))

    await call_asgi_streaming(gateway.app, gate.set)

    [row] = gateway.dao.rows.values()
    assert (row.task_id, row.state) == ('t1', state)


@pytest.mark.parametrize('fail', [False, True], ids=['ended', 'broken'])
async def test_a_stream_closes_the_upstream_once_it_is_over(fail: bool):
    gate = asyncio.Event()
    stream = GatedStream(gate, fail=fail)

    await call_asgi_streaming(streaming_gateway(stream).app, gate.set)

    assert stream.closed


async def test_a_client_that_leaves_mid_stream_closes_the_upstream():
    stream = GatedStream(asyncio.Event())  # never opened: the upstream waits

    await leave_mid_stream(streaming_gateway(stream).app)

    assert stream.closed
