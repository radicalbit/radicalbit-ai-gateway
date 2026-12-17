from starlette.datastructures import Headers

from radicalbit_ai_gateway.a2a_proxy.headers import (
    build_upstream_headers,
    response_headers,
)
from radicalbit_ai_gateway.models.a2a_agent import A2aAgent


def _agent(**kwargs) -> A2aAgent:
    return A2aAgent(agent_id='indexer', url='http://indexer.test', **kwargs)


def test_a2a_headers_are_forwarded_and_the_gateway_key_is_not():
    inbound = Headers(
        {
            'Authorization': 'Bearer sk-rb-gateway-key',
            'A2A-Version': '1.0',
            'A2A-Extensions': 'https://ext.example/x',
            'Content-Type': 'application/json',
            'Accept': 'text/event-stream',
            'Cookie': 'session=1',
        }
    )
    assert build_upstream_headers(_agent(), inbound, 1) == {
        'a2a-version': '1.0',
        'a2a-extensions': 'https://ext.example/x',
        'content-type': 'application/json',
        'accept': 'text/event-stream',
        'x-rb-a2a-hops': '1',
    }


def test_the_hop_count_replaces_the_client_one():
    inbound = Headers({'X-RB-A2A-Hops': '7'})
    assert build_upstream_headers(_agent(), inbound, 2) == {'x-rb-a2a-hops': '2'}


def test_static_headers_win_over_forwarded_ones():
    agent = _agent(
        headers={'Authorization': 'Bearer agent-token', 'A2A-Version': '0.3'}
    )
    inbound = Headers(
        {'Authorization': 'Bearer sk-rb-gateway-key', 'A2A-Version': '1.0'}
    )
    assert build_upstream_headers(agent, inbound, 1) == {
        'x-rb-a2a-hops': '1',
        'Authorization': 'Bearer agent-token',
        'A2A-Version': '0.3',
    }


def test_only_a2a_response_headers_are_relayed():
    upstream = Headers({'A2A-Version': '1.0', 'Set-Cookie': 'x=1', 'Server': 'agent'})
    assert response_headers(upstream) == {'a2a-version': '1.0'}
