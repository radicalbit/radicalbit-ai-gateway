from collections.abc import AsyncIterator
import json
from typing import Any

import httpx
import pytest
from typing_extensions import override

from tests.common.a2a import sse_frame, status_update

from radicalbit_ai_gateway.a2a_proxy.errors import A2aUpstreamError
from radicalbit_ai_gateway.a2a_proxy.upstream_client import (
    A2aUpstreamAnswer,
    A2aUpstreamClient,
    A2aUpstreamStream,
)
from radicalbit_ai_gateway.models.a2a_agent import A2aAgent

AGENT = A2aAgent(
    agent_id='indexer',
    url='http://indexer.test/rpc',
    headers={'X-Agent-Key': 'agent-secret'},
)
MESSAGE = {'jsonrpc': '2.0', 'id': 7, 'method': 'GetTask', 'params': {'id': 't1'}}
CONTENT = json.dumps(MESSAGE, indent=2).encode()  # relayed byte for byte
CLIENT_HEADERS = {
    'authorization': 'Bearer sk-rb-gateway-key',
    'a2a-version': '1.0',
    'content-type': 'application/json',
}
CARD = {'name': 'Indexer', 'skills': []}


class Recorder:
    """An agent that answers with ``response`` and keeps what it was sent."""

    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.response

    def client(self) -> A2aUpstreamClient:
        transport = httpx.MockTransport(self.handler)
        return A2aUpstreamClient(lambda: httpx.AsyncClient(transport=transport))


def _refusing_client() -> A2aUpstreamClient:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError('connection refused', request=request)

    transport = httpx.MockTransport(handler)
    return A2aUpstreamClient(lambda: httpx.AsyncClient(transport=transport))


async def _send(
    client: A2aUpstreamClient,
    observed: list[Any] | None = None,
    agent: A2aAgent = AGENT,
    client_query: list[tuple[str, str]] | None = None,
) -> A2aUpstreamAnswer | A2aUpstreamStream:
    async def on_payload(payload: Any) -> None:
        if observed is not None:
            observed.append(payload)

    return await client.send(
        agent,
        MESSAGE,
        content=CONTENT,
        client_headers=CLIENT_HEADERS,
        client_query=client_query or [],
        hops=2,
        on_payload=on_payload,
    )


def _answering(**kwargs: Any) -> Recorder:
    return Recorder(httpx.Response(200, **kwargs))


async def _read(stream: A2aUpstreamStream) -> bytes:
    try:
        return b''.join([chunk async for chunk in stream.body_iterator])
    finally:
        await stream.sent()


# ---------------------------------------------------------------------------
# send
# ---------------------------------------------------------------------------


async def test_a_request_is_sent_to_the_agents_url_as_the_client_sent_it():
    agent = _answering(json={'jsonrpc': '2.0', 'id': 7, 'result': {}})

    await _send(agent.client())

    [request] = agent.requests
    assert (request.method, str(request.url), request.content) == (
        'POST',
        AGENT.url,
        CONTENT,
    )


async def test_the_clients_query_is_added_to_the_agents_url():
    agent = _answering(json={'jsonrpc': '2.0', 'id': 7, 'result': {}})
    on_query = A2aAgent(agent_id='indexer', url='http://indexer.test/rpc?tenant=t1')

    await _send(agent.client(), agent=on_query, client_query=[('A2A-Version', '1.0')])

    assert str(agent.requests[0].url) == (
        'http://indexer.test/rpc?tenant=t1&A2A-Version=1.0'
    )


@pytest.mark.parametrize(
    ('header', 'value'),
    [
        pytest.param('a2a-version', '1.0', id='forwarded'),
        pytest.param('x-rb-a2a-hops', '2', id='hops'),
        pytest.param('x-agent-key', 'agent-secret', id='static'),
        pytest.param('authorization', None, id='gateway-key-not-forwarded'),
    ],
)
async def test_a_request_carries_the_agents_headers(header: str, value: str | None):
    agent = _answering(json={'jsonrpc': '2.0', 'id': 7, 'result': {}})

    await _send(agent.client())

    assert agent.requests[0].headers.get(header) == value


async def test_an_answer_is_read_whole_as_the_agent_sent_it():
    agent = Recorder(
        httpx.Response(
            201,
            content=b'{"jsonrpc": "2.0"}',
            headers={'content-type': 'application/json', 'a2a-version': '1.0'},
        )
    )

    answer = await _send(agent.client())

    assert isinstance(answer, A2aUpstreamAnswer)
    assert (answer.status_code, answer.content, answer.media_type) == (
        201,
        b'{"jsonrpc": "2.0"}',
        'application/json',
    )
    assert answer.headers == {'a2a-version': '1.0'}


async def test_an_answers_payload_is_observed():
    body = {'jsonrpc': '2.0', 'id': 7, 'result': {'id': 't1'}}
    observed: list[Any] = []

    await _send(_answering(json=body).client(), observed)

    assert observed == [body]


async def test_an_answer_that_is_not_json_is_observed_as_none():
    observed: list[Any] = []

    await _send(_answering(content=b'<html>').client(), observed)

    assert observed == [None]


async def test_an_unreachable_agent_is_a_sanitized_upstream_error():
    with pytest.raises(A2aUpstreamError) as raised:
        await _send(_refusing_client())

    assert (raised.value.agent_id, raised.value.code, raised.value.message) == (
        'indexer',
        -32603,
        "Upstream agent 'indexer' unreachable",
    )


async def test_an_sse_answer_is_relayed_as_a_stream():
    wire = sse_frame(7, status_update('t1', 'c1', 'TASK_STATE_WORKING'))
    agent = _answering(content=wire, headers={'content-type': 'text/event-stream'})

    stream = await _send(agent.client())

    assert isinstance(stream, A2aUpstreamStream)
    assert await _read(stream) == wire


async def test_each_sse_event_is_observed():
    events = [
        status_update('t1', 'c1', 'TASK_STATE_WORKING'),
        status_update('t1', 'c1', 'TASK_STATE_COMPLETED'),
    ]
    wire = b''.join(sse_frame(7, event) for event in events)
    agent = _answering(content=wire, headers={'content-type': 'text/event-stream'})
    observed: list[Any] = []

    stream = await _send(agent.client(), observed)
    assert isinstance(stream, A2aUpstreamStream)
    await _read(stream)

    assert [payload['result'] for payload in observed] == events


async def test_an_event_that_fails_to_be_observed_does_not_cut_the_stream():
    wire = sse_frame(7, {'a': 1}) + b'data: not json\n\n' + sse_frame(7, {'b': 2})
    agent = _answering(content=wire, headers={'content-type': 'text/event-stream'})

    stream = await _send(agent.client())
    assert isinstance(stream, A2aUpstreamStream)

    assert await _read(stream) == wire


class _BrokenStream(httpx.AsyncByteStream):
    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield sse_frame(7, status_update('t1', 'c1', 'TASK_STATE_WORKING'))
        raise httpx.ReadError('upstream went away')


async def test_a_broken_stream_ends_with_an_error_event_that_is_observed():
    agent = Recorder(
        httpx.Response(
            200, headers={'content-type': 'text/event-stream'}, stream=_BrokenStream()
        )
    )
    observed: list[Any] = []

    stream = await _send(agent.client(), observed)
    assert isinstance(stream, A2aUpstreamStream)
    raw = await _read(stream)

    error = {
        'jsonrpc': '2.0',
        'id': 7,
        'error': {
            'code': -32603,
            'message': "Upstream agent 'indexer' stream interrupted",
        },
    }
    assert raw.endswith(f'event: error\ndata: {json.dumps(error)}\n\n'.encode())
    assert observed[-1] == error


async def test_a_stream_runs_what_waits_for_it_once_it_is_sent():
    agent = _answering(content=b'', headers={'content-type': 'text/event-stream'})
    stream = await _send(agent.client())
    assert isinstance(stream, A2aUpstreamStream)
    ran: list[str] = []

    async def done() -> None:
        ran.append('done')

    stream.when_sent(done)
    await stream.sent()

    assert ran == ['done']


# ---------------------------------------------------------------------------
# get_card
# ---------------------------------------------------------------------------


async def test_a_card_is_fetched_from_the_agents_card_path():
    agent = _answering(json=CARD)

    card = await agent.client().get_card(AGENT)

    assert card == CARD
    assert (
        str(agent.requests[0].url)
        == 'http://indexer.test/rpc/.well-known/agent-card.json'
    )


async def test_a_card_fetch_carries_the_agents_static_headers():
    agent = _answering(json=CARD)

    await agent.client().get_card(AGENT)

    assert agent.requests[0].headers['x-agent-key'] == 'agent-secret'


@pytest.mark.parametrize(
    'response',
    [
        httpx.Response(500, json={'error': 'boom'}),
        httpx.Response(200, text='not json'),
        httpx.Response(200, json=['not', 'a', 'card']),
    ],
    ids=['http-error', 'invalid-json', 'not-an-object'],
)
async def test_a_bad_card_is_an_upstream_error(response: httpx.Response):
    with pytest.raises(A2aUpstreamError) as raised:
        await Recorder(response).client().get_card(AGENT)

    assert raised.value.agent_id == 'indexer'


async def test_an_unreachable_card_is_a_sanitized_upstream_error():
    with pytest.raises(A2aUpstreamError) as raised:
        await _refusing_client().get_card(AGENT)

    assert raised.value.message == "Upstream agent 'indexer' unreachable"
