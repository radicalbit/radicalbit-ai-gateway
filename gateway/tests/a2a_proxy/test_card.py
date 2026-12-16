import copy

from radicalbit_ai_gateway.a2a_proxy.card import agent_rpc_url, rewrite_card

RPC_URL = 'http://gw.test/proj/agents/a2a/agents/refunds'
GATEWAY_SCHEMES = {
    'gateway': {
        'httpAuthSecurityScheme': {
            'scheme': 'Bearer',
            'description': 'Radicalbit AI Gateway API key',
        }
    }
}
# The card the A2A SDK serves for an agent with a 1.0 and a 0.3 interface:
# the 0.3 fields ride along, the agent's 0.3 endpoint in 'url'.
DUAL_VERSION_CARD = {
    'name': 'refunds',
    'supportedInterfaces': [
        {
            'url': 'http://refunds:9203',
            'protocolBinding': 'JSONRPC',
            'protocolVersion': '1.0',
        },
        {
            'url': 'http://refunds:9203/v03',
            'protocolBinding': 'JSONRPC',
            'protocolVersion': '0.3',
        },
    ],
    'capabilities': {'streaming': True, 'extendedAgentCard': True},
    'securitySchemes': {
        'bearer': {
            'httpAuthSecurityScheme': {'scheme': 'Bearer'},
            'scheme': 'Bearer',
            'type': 'http',
        }
    },
    'securityRequirements': [{'schemes': {'bearer': {}}}],
    'preferredTransport': 'JSONRPC',
    'protocolVersion': '0.3',
    'security': [{'bearer': []}],
    'supportsAuthenticatedExtendedCard': True,
    'url': 'http://refunds:9203/v03',
    'skills': [
        {
            'id': 's',
            'securityRequirements': [{'schemes': {'bearer': {}}}],
            'security': [{'bearer': []}],
        }
    ],
}
# A card an agent built on an A2A 0.3 SDK serves.
V03_CARD = {
    'name': 'refunds',
    'protocolVersion': '0.3.0',
    'url': 'http://refunds:9203',
    'preferredTransport': 'GRPC',
    'additionalInterfaces': [
        {'url': 'http://refunds:9203', 'transport': 'GRPC'},
        {'url': 'http://refunds:9203/rpc', 'transport': 'JSONRPC'},
    ],
    'securitySchemes': {'key': {'type': 'apiKey', 'in': 'header', 'name': 'X-Key'}},
    'security': [{'key': []}],
    'skills': [{'id': 's', 'security': [{'key': []}]}],
}


def test_agent_rpc_url():
    url = agent_rpc_url('http://gw.test/', 'proj', 'agents', 'indexer')
    assert url == 'http://gw.test/proj/agents/a2a/agents/indexer'


def test_every_interface_of_a_dual_version_card_points_at_the_gateway():
    card = rewrite_card(DUAL_VERSION_CARD, RPC_URL)

    assert [i['url'] for i in card['supportedInterfaces']] == [RPC_URL, RPC_URL]
    assert card['url'] == RPC_URL
    assert card['preferredTransport'] == 'JSONRPC'


def test_a_dual_version_card_asks_for_the_gateways_key_in_both_versions():
    card = rewrite_card(DUAL_VERSION_CARD, RPC_URL)

    assert card['securitySchemes'] == {
        'gateway': {
            **GATEWAY_SCHEMES['gateway'],
            'type': 'http',
            'scheme': 'Bearer',
            'description': 'Radicalbit AI Gateway API key',
        }
    }
    assert card['securityRequirements'] == [{'schemes': {'gateway': {}}}]
    assert card['security'] == [{'gateway': []}]
    assert card['skills'] == [{'id': 's'}]


def test_a_dual_version_card_keeps_what_it_says_about_the_agent():
    card = rewrite_card(DUAL_VERSION_CARD, RPC_URL)

    assert card['protocolVersion'] == '0.3'
    assert card['supportsAuthenticatedExtendedCard'] is True
    assert card['capabilities'] == DUAL_VERSION_CARD['capabilities']


def test_a_v03_card_points_at_the_gateway_over_jsonrpc():
    card = rewrite_card(V03_CARD, RPC_URL)

    assert card['url'] == RPC_URL
    assert card['preferredTransport'] == 'JSONRPC'
    assert card['additionalInterfaces'] == [{'url': RPC_URL, 'transport': 'JSONRPC'}]
    assert card['security'] == [{'gateway': []}]
    assert card['skills'] == [{'id': 's'}]


def test_a_v03_card_gets_no_v10_interfaces():
    """An A2A 1.0 client reads a 0.3 card's interfaces from its 'url', unless
    the card lists supportedInterfaces.
    """
    assert 'supportedInterfaces' not in rewrite_card(V03_CARD, RPC_URL)


def test_a_v10_card_gets_no_v03_fields():
    card = rewrite_card(
        {
            'supportedInterfaces': [{'url': 'http://refunds:9203'}],
            'securitySchemes': {'b': {'httpAuthSecurityScheme': {'scheme': 'Bearer'}}},
        },
        RPC_URL,
    )

    assert card == {
        'supportedInterfaces': [{'url': RPC_URL}],
        'securitySchemes': GATEWAY_SCHEMES,
        'securityRequirements': [{'schemes': {'gateway': {}}}],
    }


def test_the_card_rewritten_is_left_as_it_was():
    before = copy.deepcopy(DUAL_VERSION_CARD)
    rewrite_card(DUAL_VERSION_CARD, RPC_URL)
    assert before == DUAL_VERSION_CARD
