from collections.abc import Mapping

from radicalbit_ai_gateway.models.a2a_agent import A2aAgent

# The hop count of an agent-to-agent call chain. Cooperative: it only limits
# loops if agents propagate it on their own calls through the gateway.
HOPS_HEADER = 'x-rb-a2a-hops'
# The client headers that reach the agent. Agents built on the A2A SDK refuse
# a request without A2A-Version. Authorization carries the gateway key: never
# forwarded.
FORWARDED_REQUEST_HEADERS = ('a2a-version', 'a2a-extensions', 'content-type', 'accept')
FORWARDED_RESPONSE_HEADERS = ('a2a-version', 'a2a-extensions')


def build_upstream_headers(
    agent: A2aAgent, inbound_headers: Mapping[str, str], hops: int
) -> dict[str, str]:
    """Build the headers sent to an upstream agent: the forwarded client
    headers, the hop count, then the agent's static headers, which win.
    """
    headers = {
        name: inbound_headers[name]
        for name in FORWARDED_REQUEST_HEADERS
        if name in inbound_headers
    }
    headers[HOPS_HEADER] = str(hops)
    for name, value in agent.headers.items():
        headers.pop(name.lower(), None)
        headers[name] = value
    return headers


def response_headers(upstream_headers: Mapping[str, str]) -> dict[str, str]:
    """Return the upstream response headers relayed to the client."""
    return {
        name: upstream_headers[name]
        for name in FORWARDED_RESPONSE_HEADERS
        if name in upstream_headers
    }
