"""An agent's card as the gateway serves it, on raw dicts: the agent's own,
pointed at the gateway.

A card can carry A2A 0.3 fields next to its 1.0 ones: the A2A SDK adds them
to the card of an agent that also serves 0.3 (``url``, ``preferredTransport``,
``additionalInterfaces``, ``security``, and ``type``/``scheme`` in each
security scheme). Both are rewritten, so neither points a client past the
gateway.
"""

import copy
from typing import Any

# Where an agent serves its card, relative to its URL
CARD_PATH = '/.well-known/agent-card.json'
GATEWAY_SCHEME = 'gateway'
GATEWAY_SCHEME_DESCRIPTION = 'Radicalbit AI Gateway API key'
JSONRPC_BINDING = 'JSONRPC'


def agent_rpc_url(
    base_url: str, project_name: str, route_name: str, agent_id: str
) -> str:
    """Return where the gateway serves the agent's JSON-RPC endpoint."""
    return f'{base_url.rstrip("/")}/{project_name}/{route_name}/a2a/agents/{agent_id}'


def rewrite_card(card: dict[str, Any], rpc_url: str) -> dict[str, Any]:
    """Point the card at the gateway and replace its security with the
    gateway's bearer key.

    Only JSON-RPC interfaces are kept: that is the only binding the gateway
    proxies. ``card`` is left as it was.
    """
    out = copy.deepcopy(card)
    if 'supportedInterfaces' in out:
        out['supportedInterfaces'] = [
            {**iface, 'url': rpc_url}
            for iface in out['supportedInterfaces']
            if iface.get('protocolBinding', JSONRPC_BINDING) == JSONRPC_BINDING
        ]
    legacy = 'url' in out
    if legacy:
        out['url'] = rpc_url
        if 'preferredTransport' in out:
            out['preferredTransport'] = JSONRPC_BINDING
    if 'additionalInterfaces' in out:
        out['additionalInterfaces'] = [
            {**iface, 'url': rpc_url}
            for iface in out['additionalInterfaces']
            if iface.get('transport', JSONRPC_BINDING) == JSONRPC_BINDING
        ]
    scheme: dict[str, Any] = {
        'httpAuthSecurityScheme': {
            'scheme': 'Bearer',
            'description': GATEWAY_SCHEME_DESCRIPTION,
        }
    }
    if legacy:
        scheme |= {
            'type': 'http',
            'scheme': 'Bearer',
            'description': GATEWAY_SCHEME_DESCRIPTION,
        }
    out['securitySchemes'] = {GATEWAY_SCHEME: scheme}
    out['securityRequirements'] = [{'schemes': {GATEWAY_SCHEME: {}}}]
    if legacy or 'security' in out:
        out['security'] = [{GATEWAY_SCHEME: []}]
    out.pop('signatures', None)  # the rewrite invalidates upstream signatures
    for skill in out.get('skills', []):
        # They name upstream schemes
        skill.pop('securityRequirements', None)
        skill.pop('security', None)
    return out
