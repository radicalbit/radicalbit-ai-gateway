"""The trace of an A2A call, against a real OTel pipeline: the request's span
(``a2a_request.workflow``) and the agent call's (``a2a_upstream_request.task``).
"""

import asyncio
from collections.abc import AsyncIterator, Callable
import json
from typing import Any
from unittest.mock import patch

import httpx
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.trace import StatusCode
import pytest
from typing_extensions import override

from tests.common.a2a import (
    COMPLETED,
    EVENTS_PROCESSOR,
    WORKFLOW,
    WORKING,
    GatedStream,
    Gateway,
    rpc,
    send_params,
    sse_frame,
    status_update,
    streaming_gateway,
)

ROOT_SPAN = 'a2a_request.workflow'
AGENT_SPAN = 'a2a_upstream_request.task'
CARD_SPAN = 'a2a_upstream_card.task'
A2A_ATTR = 'traceloop.association.properties.rb.gateway.'
PARAMS = send_params()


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


async def _spans_of(
    span_collector: Any, send: Callable[[], Any]
) -> dict[str, ReadableSpan]:
    """Return the gateway's spans one call leaves, by name; ``send`` makes the
    call. The fake agent's FastAPI spans are left out.
    """
    span_collector.spans.clear()
    span_collector.on = True
    try:
        res = await send()
    finally:
        span_collector.on = False
    assert res.status_code == 200
    gateway_spans: list[ReadableSpan] = [
        span
        for span in span_collector.spans
        if span.name.endswith(('.workflow', '.task'))
    ]
    spans = {span.name: span for span in gateway_spans}
    assert len(spans) == len(gateway_spans)
    return spans


async def _send_message_spans(
    gw: Gateway, span_collector: Any
) -> dict[str, ReadableSpan]:
    return await _spans_of(span_collector, lambda: gw.rpc('SendMessage', PARAMS))


def _attr(span: ReadableSpan, name: str) -> object:
    return (span.attributes or {}).get(f'{A2A_ATTR}{name}')


def _io(span: ReadableSpan, name: str) -> Any:
    raw = (span.attributes or {})[f'traceloop.entity.{name}']
    assert isinstance(raw, str)
    return json.loads(raw)


def _is_child(span: ReadableSpan, parent: ReadableSpan) -> bool:
    return span.parent is not None and span.parent.span_id == parent.context.span_id


def _lasts(span: ReadableSpan) -> int:
    assert span.start_time is not None
    assert span.end_time is not None
    return span.end_time - span.start_time


class SlowStream(httpx.AsyncByteStream):
    """Two events, a pause between them."""

    PAUSE = 0.05

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield sse_frame(1, status_update('t1', 'c1', WORKING))
        await asyncio.sleep(self.PAUSE)
        yield sse_frame(1, status_update('t1', 'c1', COMPLETED))


async def _streamed_spans(
    stream: httpx.AsyncByteStream, span_collector: Any
) -> dict[str, ReadableSpan]:
    gateway = streaming_gateway(stream)
    async with gateway.client:
        return await _spans_of(
            span_collector,
            lambda: gateway.rpc('SendStreamingMessage', send_params()),
        )


# ---------------------------------------------------------------------------
# A call answered whole
# ---------------------------------------------------------------------------


async def test_the_agent_call_is_a_child_span_of_the_request(
    gw: Gateway, span_collector: Any
):
    spans = await _send_message_spans(gw, span_collector)

    assert _is_child(spans[AGENT_SPAN], spans[ROOT_SPAN])


async def test_the_agent_call_is_an_invocation(gw: Gateway, span_collector: Any):
    spans = await _send_message_spans(gw, span_collector)

    assert _attr(spans[AGENT_SPAN], 'operation_category') == 'invocation'
    assert _attr(spans[ROOT_SPAN], 'operation_category') == 'endpoint'


async def test_the_agent_call_records_the_agents_http_status(
    gw: Gateway, span_collector: Any
):
    spans = await _send_message_spans(gw, span_collector)

    assert _attr(spans[AGENT_SPAN], 'a2a_upstream_status') == '200'


async def test_the_agent_call_records_the_request_in_and_the_answer_out(
    gw: Gateway, span_collector: Any
):
    spans = await _send_message_spans(gw, span_collector)

    agent = spans[AGENT_SPAN]
    _, agent_in, message = _io(agent, 'input')['args']
    assert message == rpc('SendMessage', PARAMS)
    assert agent_in['agent_id'] == 'indexer'
    assert _io(agent, 'output')['result']['task']['id'] == _attr(agent, 'a2a_task_id')


async def test_the_agents_url_and_headers_never_reach_the_trace(
    gw: Gateway, span_collector: Any
):
    spans = await _send_message_spans(gw, span_collector)

    attributes = json.dumps(dict(spans[AGENT_SPAN].attributes or {}))
    assert 'agent-secret' not in attributes
    assert 'indexer.test' not in attributes


async def test_the_request_span_says_how_the_call_ended(
    gw: Gateway, span_collector: Any
):
    spans = await _send_message_spans(gw, span_collector)

    root, agent = spans[ROOT_SPAN], spans[AGENT_SPAN]
    assert _attr(root, 'a2a_task_id') == _attr(agent, 'a2a_task_id')
    assert _attr(root, 'a2a_state') == 'TASK_STATE_WORKING'
    assert root.status.status_code is not StatusCode.ERROR
    assert agent.status.status_code is not StatusCode.ERROR


async def test_an_agents_jsonrpc_error_fails_both_spans(
    gw: Gateway, span_collector: Any
):
    spans = await _spans_of(span_collector, lambda: gw.rpc('NoSuchMethod', {}))

    for span in (spans[AGENT_SPAN], spans[ROOT_SPAN]):
        assert span.status.status_code is StatusCode.ERROR
        assert span.status.description == 'Method not found'
        assert _attr(span, 'a2a_error_code') == '-32601'


async def test_an_unreachable_agent_fails_the_agent_call_span(
    gw: Gateway, span_collector: Any
):
    spans = await _spans_of(
        span_collector, lambda: gw.rpc('SendMessage', send_params(), agent='ghost')
    )

    agent = spans[AGENT_SPAN]
    assert agent.status.status_code is StatusCode.ERROR
    assert [event.name for event in agent.events] == ['exception']


async def test_an_unreachable_agent_fails_the_request_span(
    gw: Gateway, span_collector: Any
):
    spans = await _spans_of(
        span_collector, lambda: gw.rpc('SendMessage', send_params(), agent='ghost')
    )

    root = spans[ROOT_SPAN]
    assert root.status.status_code is StatusCode.ERROR
    assert root.status.description == "Upstream agent 'ghost' unreachable"
    assert _attr(root, 'a2a_denied') == 'upstream_unreachable'


async def test_a_refused_call_never_calls_the_agent(gw: Gateway, span_collector: Any):
    headers = {**WORKFLOW, 'X-RB-A2A-Hops': '3'}
    spans = await _spans_of(
        span_collector, lambda: gw.rpc('GetTask', {'id': 't1'}, headers=headers)
    )

    assert AGENT_SPAN not in spans


async def test_a_refused_call_fails_the_request_span(gw: Gateway, span_collector: Any):
    headers = {**WORKFLOW, 'X-RB-A2A-Hops': '3'}
    spans = await _spans_of(
        span_collector, lambda: gw.rpc('GetTask', {'id': 't1'}, headers=headers)
    )

    root = spans[ROOT_SPAN]
    assert root.status.status_code is StatusCode.ERROR
    assert (_attr(root, 'a2a_denied'), _attr(root, 'a2a_error_code')) == (
        'hop_limit',
        '-32000',
    )


async def test_a_card_fetch_is_a_child_span_of_the_catalog(
    gw: Gateway, span_collector: Any
):
    span_collector.spans.clear()
    span_collector.on = True
    try:
        await gw.client.get(
            '/proj/agents/a2a/agents', params={'name': 'indexer'}, headers=WORKFLOW
        )
    finally:
        span_collector.on = False

    spans = {span.name: span for span in span_collector.spans}
    assert _is_child(spans[CARD_SPAN], spans['a2a_catalog.workflow'])


# ---------------------------------------------------------------------------
# A streamed call
# ---------------------------------------------------------------------------


async def test_a_streamed_call_is_traced_until_the_stream_ends(span_collector: Any):
    spans = await _streamed_spans(SlowStream(), span_collector)

    root, agent = spans[ROOT_SPAN], spans[AGENT_SPAN]
    assert _is_child(agent, root)
    assert _lasts(agent) >= int(SlowStream.PAUSE * 1e9)
    assert root.end_time is not None
    assert agent.end_time is not None
    assert root.end_time >= agent.end_time


@pytest.mark.parametrize('span', [ROOT_SPAN, AGENT_SPAN], ids=['request', 'agent'])
async def test_a_streamed_call_records_the_last_state_on_both_spans(
    span_collector: Any, span: str
):
    spans = await _streamed_spans(SlowStream(), span_collector)

    assert (_attr(spans[span], 'a2a_task_id'), _attr(spans[span], 'a2a_state')) == (
        't1',
        COMPLETED,
    )
    assert spans[span].status.status_code is not StatusCode.ERROR


async def test_a_streamed_call_records_the_events_out(span_collector: Any):
    spans = await _streamed_spans(SlowStream(), span_collector)

    assert [event['result'] for event in _io(spans[AGENT_SPAN], 'output')] == [
        status_update('t1', 'c1', WORKING),
        status_update('t1', 'c1', COMPLETED),
    ]


async def test_a_broken_stream_records_its_error_event_out(span_collector: Any):
    gate = asyncio.Event()
    gate.set()
    spans = await _streamed_spans(GatedStream(gate, fail=True), span_collector)

    *_, last = _io(spans[AGENT_SPAN], 'output')
    assert last['error']['message'] == "Upstream agent 'indexer' stream interrupted"


async def test_a_broken_stream_fails_both_spans(span_collector: Any):
    gate = asyncio.Event()
    gate.set()
    spans = await _streamed_spans(GatedStream(gate, fail=True), span_collector)

    assert spans[AGENT_SPAN].status.status_code is StatusCode.ERROR
    root = spans[ROOT_SPAN]
    assert root.status.status_code is StatusCode.ERROR
    assert root.status.description == "Upstream agent 'indexer' stream interrupted"
    assert _attr(root, 'a2a_error_code') == '-32603'
