import httpx
import pytest

from radicalbit_ai_gateway.a2a_proxy.errors import A2aUpstreamError
from radicalbit_ai_gateway.a2a_proxy.upstream_client import A2aUpstreamClient
from radicalbit_ai_gateway.models.a2a_agent import A2aAgent
from radicalbit_ai_gateway.services.a2a_catalog_service import A2aCatalogService

BASE_URL = 'http://gw.test/'
INDEXER = A2aAgent(
    agent_id='indexer', url='http://indexer:9101/', headers={'X-Agent-Token': 's3cret'}
)
PDF = A2aAgent(agent_id='pdf-generator', url='http://pdf:9102', card_path='/card.json')
GHOST = A2aAgent(agent_id='ghost', url='http://ghost:9103')

CARDS = {
    'http://indexer:9101/.well-known/agent-card.json': {
        'name': 'Indexer',
        'supportedInterfaces': [
            {
                'url': 'http://indexer:9101',
                'protocolBinding': 'JSONRPC',
                'protocolVersion': '1.0',
            },
            {'url': 'http://indexer:9101/grpc', 'protocolBinding': 'GRPC'},
        ],
        'securitySchemes': {'upstream': {'apiKeySecurityScheme': {'name': 'k'}}},
        'securityRequirements': [{'schemes': {'upstream': {}}}],
        'signatures': [{'protected': 'x', 'signature': 'y'}],
        'skills': [
            {
                'id': 'index',
                'name': 'Index documents',
                'description': 'Indexes SharePoint contracts',
                'tags': ['index', 'sharepoint'],
                'securityRequirements': [{'schemes': {'upstream': {}}}],
            }
        ],
    },
    'http://pdf:9102/card.json': {
        'name': 'PDF',
        'supportedInterfaces': [{'url': 'http://pdf:9102'}],
        'skills': [
            {
                'id': 'pdf',
                'name': 'Generate PDF',
                'description': 'Renders a report',
                'tags': ['pdf'],
            }
        ],
    },
}


class Upstream:
    def __init__(self):
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        card = CARDS.get(str(request.url))
        if card is None:
            raise httpx.ConnectError('connection refused', request=request)
        return httpx.Response(200, json=card)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
def service(upstream) -> A2aCatalogService:
    return A2aCatalogService(A2aUpstreamClient(http_client_factory=upstream.client))


def test_agent_rpc_url():
    url = A2aCatalogService.agent_rpc_url(BASE_URL, 'proj', 'agents', 'indexer')
    assert url == 'http://gw.test/proj/agents/a2a/agents/indexer'


async def test_card_is_rewritten_to_point_at_the_gateway(service, upstream):
    card = await service.card(BASE_URL, 'proj', 'agents', INDEXER)

    assert card['supportedInterfaces'] == [
        {
            'url': 'http://gw.test/proj/agents/a2a/agents/indexer',
            'protocolBinding': 'JSONRPC',
            'protocolVersion': '1.0',
        }
    ]
    assert card['securitySchemes'] == {
        'gateway': {
            'httpAuthSecurityScheme': {
                'scheme': 'Bearer',
                'description': 'Radicalbit AI Gateway API key',
            }
        }
    }
    assert card['securityRequirements'] == [{'schemes': {'gateway': {}}}]
    assert 'signatures' not in card
    assert 'securityRequirements' not in card['skills'][0]
    # The upstream card is left as it was, for the next rewrite
    upstream_card = CARDS['http://indexer:9101/.well-known/agent-card.json']
    assert 'signatures' in upstream_card
    # Static headers only reach the upstream
    assert upstream.requests[0].headers['X-Agent-Token'] == 's3cret'


async def test_interface_without_binding_counts_as_jsonrpc(service):
    card = await service.card(BASE_URL, 'proj', 'agents', PDF)
    assert card['supportedInterfaces'] == [
        {'url': 'http://gw.test/proj/agents/a2a/agents/pdf-generator'}
    ]


async def test_unreachable_agent_raises(service):
    with pytest.raises(A2aUpstreamError, match="'ghost' unreachable"):
        await service.card(BASE_URL, 'proj', 'agents', GHOST)


@pytest.mark.parametrize(
    'response',
    [
        httpx.Response(500, json={'error': 'boom'}),
        httpx.Response(200, text='not json'),
        httpx.Response(200, json=['not', 'a', 'card']),
    ],
    ids=['http-error', 'invalid-json', 'not-an-object'],
)
async def test_bad_upstream_card_is_unreachable(response):
    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response))

    service = A2aCatalogService(A2aUpstreamClient(http_client_factory=client))
    with pytest.raises(A2aUpstreamError):
        await service.card(BASE_URL, 'proj', 'agents', INDEXER)


async def test_upstream_card_is_cached_per_project(service, upstream):
    await service.card(BASE_URL, 'proj', 'agents', INDEXER)
    # Another route and base URL reuse the upstream card, rewritten for them
    card = await service.card('http://other', 'proj', 'other', INDEXER)
    assert card['supportedInterfaces'][0]['url'] == (
        'http://other/proj/other/a2a/agents/indexer'
    )
    assert len(upstream.requests) == 1

    await service.card(BASE_URL, 'proj2', 'agents', INDEXER)
    assert len(upstream.requests) == 2


async def test_expired_card_is_fetched_again(upstream):
    service = A2aCatalogService(
        A2aUpstreamClient(http_client_factory=upstream.client), ttl_seconds=0
    )
    await service.card(BASE_URL, 'proj', 'agents', INDEXER)
    await service.card(BASE_URL, 'proj', 'agents', INDEXER)
    assert len(upstream.requests) == 2


async def _catalog(service, tag=None, skill=None, name=None):
    """Return the catalog as the endpoint answers it, in JSON."""
    catalog = await service.catalog(
        BASE_URL, 'proj', 'agents', [INDEXER, PDF, GHOST], tag, skill, name
    )
    return catalog.model_dump(mode='json')


async def test_catalog_lists_cards_and_reports_unreachable_agents(service):
    body = await _catalog(service)

    assert [a['name'] for a in body['agents']] == ['indexer', 'pdf-generator']
    assert body['agents'][0]['card_url'] == (
        'http://gw.test/proj/agents/a2a/agents/indexer/.well-known/agent-card.json'
    )
    assert body['agents'][0]['card'] == await service.card(
        BASE_URL, 'proj', 'agents', INDEXER
    )
    assert body['unreachable'] == ['ghost']


@pytest.mark.parametrize(
    ('filters', 'expected'),
    [
        pytest.param({'tag': 'index'}, ['indexer'], id='tag'),
        pytest.param({'tag': 'inde'}, [], id='tag-is-exact'),
        pytest.param({'skill': 'RENDER'}, ['pdf-generator'], id='skill-description'),
        pytest.param({'skill': 'index'}, ['indexer'], id='skill-id'),
        pytest.param({'skill': 'generate'}, ['pdf-generator'], id='skill-name'),
        pytest.param({'tag': 'pdf', 'skill': 'index'}, [], id='filters-combine'),
    ],
)
async def test_catalog_filters(service, filters, expected):
    body = await _catalog(service, **filters)
    assert [a['name'] for a in body['agents']] == expected


async def test_name_filter_fetches_only_that_card(service, upstream):
    body = await _catalog(service, name='pdf-generator')

    assert [a['name'] for a in body['agents']] == ['pdf-generator']
    assert body['unreachable'] == []
    assert [str(r.url) for r in upstream.requests] == ['http://pdf:9102/card.json']
