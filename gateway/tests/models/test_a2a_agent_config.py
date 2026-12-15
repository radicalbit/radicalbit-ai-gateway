import pytest

from radicalbit_ai_gateway.models.gateway_config import GatewayConfig

INDEXER = {
    'agent_id': 'indexer',
    'url': 'http://indexer:9101',
    'headers': {'Authorization': '__secret_placeholder__'},
}
PDF = {'agent_id': 'pdf-generator', 'url': 'http://pdf:9102', 'timeout': 30}


def _config(a2a_agents=None, route=None):
    raw = {
        'chat_models': [{'model_id': 'm1', 'model': 'openai/gpt-4o'}],
        'routes': {'my_route': route or {'chat_models': ['m1']}},
    }
    if a2a_agents is not None:
        raw['a2a_agents'] = a2a_agents
    return raw


def test_agents_parse_with_defaults_and_route_references_resolve():
    config = GatewayConfig.model_validate(
        _config(
            [INDEXER, PDF],
            {'chat_models': ['m1'], 'a2a_agents': ['pdf-generator', 'indexer']},
        )
    )

    indexer = config.a2a_agents_by_id['indexer']
    assert indexer.card_path == '/.well-known/agent-card.json'
    assert indexer.timeout == 300
    assert indexer.headers == {'Authorization': '__secret_placeholder__'}
    assert config.a2a_agents_by_id['pdf-generator'].headers == {}
    resolved = config.get_route_a2a_agents('my_route')
    assert [a.agent_id for a in resolved] == ['pdf-generator', 'indexer']
    assert config.routes['my_route'].a2a_max_hops is None


def test_get_route_a2a_agents_empty_for_route_without_agents():
    config = GatewayConfig.model_validate(_config([INDEXER]))
    assert config.get_route_a2a_agents('my_route') == []
    assert config.get_route_a2a_agents('unknown_route') == []


def test_a2a_only_route_is_valid():
    config = GatewayConfig.model_validate(
        {
            'a2a_agents': [INDEXER],
            'routes': {'agents': {'a2a_agents': ['indexer'], 'a2a_max_hops': 5}},
        }
    )
    assert config.routes['agents'].a2a_max_hops == 5
    assert [a.agent_id for a in config.get_route_a2a_agents('agents')] == ['indexer']


@pytest.mark.parametrize(
    ('a2a_agents', 'route', 'match'),
    [
        pytest.param(
            [{**INDEXER, 'unexpected': True}], None, 'unexpected', id='unknown-key'
        ),
        pytest.param([{'agent_id': 'indexer'}], None, 'url', id='missing-url'),
        pytest.param(
            [INDEXER, {**PDF, 'agent_id': 'Indexer'}],
            None,
            r'unique agent_id \(case-insensitively\)\. Duplicates found: Indexer, indexer',
            id='case-variant-duplicate-agent-ids',
        ),
        pytest.param(
            [INDEXER],
            {'chat_models': ['m1'], 'a2a_agents': ['missing']},
            'not declared in top-level a2a_agents: missing',
            id='route-references-undefined-agent-id',
        ),
        pytest.param(
            [INDEXER],
            {'chat_models': ['m1'], 'a2a_agents': ['indexer', 'indexer']},
            'duplicate a2a_agents: indexer',
            id='duplicate-route-references',
        ),
        pytest.param(
            [INDEXER],
            {'a2a_agents': []},
            'or a2a_agents',
            id='route-with-neither-models-nor-agents',
        ),
        pytest.param(
            [INDEXER],
            {'a2a_agents': ['indexer'], 'a2a_max_hops': 0},
            'greater than or equal to 1',
            id='zero-max-hops',
        ),
        pytest.param(
            [{**INDEXER, 'agent_id': '  '}], None, 'empty', id='blank-agent-id'
        ),
        pytest.param(
            [{**INDEXER, 'agent_id': 'my agent'}],
            None,
            'whitespace',
            id='agent-id-space',
        ),
        pytest.param(
            [{**INDEXER, 'agent_id': 'a/b'}], None, "must not contain '/'", id='slash'
        ),
        pytest.param([{**INDEXER, 'timeout': 0}], None, 'greater than 0', id='timeout'),
    ],
)
def test_invalid_a2a_config_rejected(a2a_agents, route, match):
    with pytest.raises(ValueError, match=match):
        GatewayConfig.model_validate(_config(a2a_agents, route))
