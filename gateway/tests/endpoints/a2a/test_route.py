"""The A2A endpoints against fake upstream agents served in-process: the
catalog, the cards, admission and the proxy. Streaming is in
``test_streaming``, what a call records in ``test_events``, its trace in
``tests/a2a_proxy/test_span_attributes``.
"""

from collections.abc import AsyncIterator, Callable
from typing import Any
from unittest.mock import MagicMock, patch
import uuid

import httpx
import pytest

from tests.common.a2a import (
    BASE,
    EVENTS_PROCESSOR,
    KEYS,
    OTHER,
    PATH,
    PROJECT_UUID,
    WORKFLOW,
    Gateway,
    agent_answering,
    error,
    rpc,
    send_params,
)

from radicalbit_ai_gateway.db.dao.project_budget_limit_dao import ProjectBudgetLimitDAO
from radicalbit_ai_gateway.limiting.limits import Demand, RequestLimits
from radicalbit_ai_gateway.metrics.define_metrics import total_requests_counter
from radicalbit_ai_gateway.utils.request_context import current_route_config_ctx

A2A_SERVICE = 'radicalbit_ai_gateway.services.a2a_service'
CARD = f'{BASE}/agents/indexer/.well-known/agent-card.json'
GW_AGENTS = 'http://gw.test/proj/agents/a2a/agents'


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


async def _catalog(gw: Gateway, **params: str) -> dict[str, Any]:
    res = await gw.client.get(f'{BASE}/agents', params=params, headers=WORKFLOW)
    assert res.status_code == 200
    return res.json()


# ---------------------------------------------------------------------------
# Catalog and cards
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ('params', 'expected'),
    [
        pytest.param({}, ['indexer', 'pdf-generator'], id='all'),
        pytest.param({'tag': 'index'}, ['indexer'], id='tag'),
        pytest.param({'skill': 'RENDER'}, ['pdf-generator'], id='skill'),
        pytest.param({'name': 'pdf-generator'}, ['pdf-generator'], id='name'),
    ],
)
async def test_the_catalog_lists_the_routes_agents_that_match(
    gw: Gateway, params: dict[str, str], expected: list[str]
):
    body = await _catalog(gw, **params)

    assert [a['name'] for a in body['agents']] == expected


async def test_the_catalog_reports_an_unreachable_agent(gw: Gateway):
    body = await _catalog(gw)

    assert body['unreachable'] == ['ghost']


async def test_the_catalog_points_at_the_cards_the_gateway_serves(gw: Gateway):
    body = await _catalog(gw, name='indexer')

    assert body['agents'][0]['card_url'] == (
        f'{GW_AGENTS}/indexer/.well-known/agent-card.json'
    )


async def test_the_catalogs_cards_point_at_the_gateway(gw: Gateway):
    body = await _catalog(gw, name='indexer')

    assert body['agents'][0]['card']['supportedInterfaces'] == [
        {
            'url': f'{GW_AGENTS}/indexer',
            'protocolBinding': 'JSONRPC',
            'protocolVersion': '1.0',
        }
    ]


async def test_a_card_is_public(gw: Gateway):
    res = await gw.client.get(CARD)

    assert res.status_code == 200


async def test_a_card_points_at_the_gateway(gw: Gateway):
    card = (await gw.client.get(CARD)).json()

    assert card['supportedInterfaces'][0]['url'] == f'{GW_AGENTS}/indexer'


async def test_a_card_asks_for_the_gateways_key(gw: Gateway):
    card = (await gw.client.get(CARD)).json()

    assert list(card['securitySchemes']) == ['gateway']


async def test_a_card_drops_the_agents_signatures(gw: Gateway):
    card = (await gw.client.get(CARD)).json()

    assert 'signatures' not in card


async def test_the_extended_card_is_served_as_the_public_one(gw: Gateway):
    """A client replaces the public card with the extended one: it must not
    point past the gateway either.
    """
    public = (await gw.client.get(CARD)).json()

    res = await gw.rpc('GetExtendedAgentCard', {}, rid=4)

    assert res.json() == {'jsonrpc': '2.0', 'id': 4, 'result': public}


async def test_an_extended_card_error_is_relayed_as_the_agent_sent_it():
    body = error(4, -32007, 'Extended agent card not configured')

    gateway = agent_answering(lambda _: httpx.Response(200, json=body))
    async with gateway.client:
        res = await gateway.rpc('GetExtendedAgentCard', {}, rid=4)

    assert res.json() == body


@pytest.mark.parametrize(
    'path',
    [
        pytest.param(
            '/proj/agents/a2a/agents/nope/.well-known/agent-card.json',
            id='unknown-agent',
        ),
        pytest.param(
            '/proj/other/a2a/agents/indexer/.well-known/agent-card.json',
            id='agent-of-another-route',
        ),
        pytest.param(
            '/proj/bare/a2a/agents/indexer/.well-known/agent-card.json',
            id='route-without-agents',
        ),
        pytest.param(
            '/proj/nope/a2a/agents/indexer/.well-known/agent-card.json',
            id='unknown-route',
        ),
        pytest.param(
            '/nope/agents/a2a/agents/indexer/.well-known/agent-card.json',
            id='unknown-project',
        ),
    ],
)
async def test_the_card_of_an_agent_not_on_the_route_is_404(gw: Gateway, path: str):
    res = await gw.client.get(path)

    assert res.status_code == 404
    assert gw.fake.calls == []


async def test_the_card_of_an_unreachable_agent_is_502(gw: Gateway):
    res = await gw.client.get(f'{BASE}/agents/ghost/.well-known/agent-card.json')

    assert res.status_code == 502
    assert res.json()['error']['code'] == 'a2a_agent_unreachable'


# ---------------------------------------------------------------------------
# Admission
# ---------------------------------------------------------------------------

GET_ENDPOINTS = pytest.mark.parametrize(
    'endpoint',
    [pytest.param('agents', id='catalog'), pytest.param('tasks', id='tasks')],
)


@GET_ENDPOINTS
async def test_a_get_without_a_key_is_401(gw: Gateway, endpoint: str):
    res = await gw.client.get(f'{BASE}/{endpoint}')

    assert res.status_code == 401


@GET_ENDPOINTS
async def test_a_get_with_an_invalid_key_is_401(gw: Gateway, endpoint: str):
    res = await gw.client.get(
        f'{BASE}/{endpoint}', headers={'Authorization': 'Bearer nope'}
    )

    assert res.status_code == 401


async def test_a_call_without_a_key_is_a_jsonrpc_error(gw: Gateway):
    res = await gw.client.post(PATH, json=rpc('GetTask', {'id': 'x'}, rid='abc'))

    assert res.status_code == 200
    assert res.json() == error('abc', -32600, 'Missing API key')
    assert gw.fake.calls == []


@GET_ENDPOINTS
async def test_a_get_with_a_key_not_bound_to_the_route_is_403(endpoint: str):
    gateway = Gateway(key_bound=False)
    async with gateway.client:
        res = await gateway.client.get(f'{BASE}/{endpoint}', headers=WORKFLOW)

    assert res.status_code == 403
    assert res.json()['error']['code'] == 'a2a_key_not_bound'


async def test_a_call_with_a_key_not_bound_to_the_route_is_a_jsonrpc_error():
    gateway = Gateway(key_bound=False)
    async with gateway.client:
        res = await gateway.rpc('SendMessage', send_params(), rid=5)

    assert res.status_code == 200
    assert res.json() == error(5, -32600, 'API Key not associated with route agents')
    assert gateway.fake.calls == []


async def test_the_binding_checked_is_the_keys_to_the_route():
    gateway = Gateway()
    async with gateway.client:
        await gateway.rpc('SendMessage', send_params())

    gateway.group_service.check_key_uuid_for_route.assert_called_with(
        'proj/agents', uuid.UUID(KEYS['key-workflow'].api_key_uuid)
    )


@pytest.mark.parametrize(
    ('path', 'message'),
    [
        pytest.param(
            '/proj/nope/a2a/agents/indexer',
            "Unknown project or route: 'proj/nope'",
            id='unknown-route',
        ),
        pytest.param(
            '/proj/agents/a2a/agents/nope',
            "Unknown agent 'nope' on 'proj/agents'",
            id='unknown-agent',
        ),
        pytest.param(
            '/proj/bare/a2a/agents/indexer',
            "No A2A agents on 'proj/bare'",
            id='route-without-agents',
        ),
    ],
)
async def test_a_call_to_an_unknown_route_or_agent_is_a_jsonrpc_error(
    gw: Gateway, path: str, message: str
):
    res = await gw.client.post(
        path, json=rpc('SendMessage', send_params(), rid=2), headers=WORKFLOW
    )

    assert res.status_code == 200
    assert res.json() == error(2, -32600, message)
    assert gw.fake.calls == []


@GET_ENDPOINTS
async def test_an_unknown_route_on_a_get_is_told_only_to_an_authenticated_caller(
    gw: Gateway, endpoint: str
):
    res = await gw.client.get(f'/proj/nope/a2a/{endpoint}')

    assert res.status_code == 401


@GET_ENDPOINTS
async def test_an_unknown_route_on_a_get_answers_with_its_own_error(
    gw: Gateway, endpoint: str
):
    res = await gw.client.get(f'/proj/nope/a2a/{endpoint}', headers=WORKFLOW)

    assert res.status_code == 404
    assert res.json()['error'] == {
        'message': "Unknown project or route: 'proj/nope'",
        'type': 'a2a_error',
        'param': None,
        'code': 'a2a_route_not_found',
    }


@GET_ENDPOINTS
async def test_a_get_on_a_route_without_agents_is_404(gw: Gateway, endpoint: str):
    res = await gw.client.get(f'/proj/bare/a2a/{endpoint}', headers=WORKFLOW)

    assert res.status_code == 404
    assert res.json()['error']['message'] == "No A2A agents on 'proj/bare'"


async def test_an_unauthenticated_call_is_attributed_to_its_route_and_project(
    gw: Gateway,
):
    """The request is attributed before any check can refuse it."""
    with patch(f'{A2A_SERVICE}.set_trace_attributes') as mock_set_attrs:
        await gw.client.post(PATH, json=rpc('SendMessage', send_params()))

    recorded = mock_set_attrs.call_args_list[0].kwargs
    assert (recorded['project_uuid'], recorded['project_name']) == (
        str(PROJECT_UUID),
        'proj',
    )
    assert recorded['route_name'] == 'agents'


async def test_an_a2a_request_reads_no_project_budget():
    """Project budgets cap cost, which an A2A call does not spend through the
    gateway: its admission resolves the route's and the credential's limits
    only, with no read of the project's budget limits.
    """
    dao = MagicMock(spec_set=ProjectBudgetLimitDAO)
    gateway = Gateway(project_budget_limit_dao=dao)

    async with gateway.client:
        with patch.object(RequestLimits, 'check', autospec=True) as check:
            await gateway.rpc('SendMessage', send_params())

    dao.get_by_project_uuid.assert_not_called()
    assert check.await_args is not None
    assert not check.await_args.args[0].applies(Demand(cost_room=True))


@patch('radicalbit_ai_gateway.limiting.limits.emit_event', autospec=True)
async def test_the_rate_limit_is_enforced_on_a2a_calls(mock_emit_event):
    gateway = Gateway(
        agents_route={'rate_limiting': {'max_requests': 2, 'window_size': '1 minute'}}
    )
    async with gateway.client:
        await gateway.rpc('ListTasks', {}, rid=1)
        await gateway.rpc('ListTasks', {}, rid=2)
        res = await gateway.rpc('ListTasks', {}, rid=3)

    assert res.status_code == 200
    assert res.json()['error']['code'] == -32600
    assert len(gateway.fake.calls) == 2


async def test_the_request_is_recorded_in_the_http_metrics(gw: Gateway):
    with patch.object(total_requests_counter, 'add') as add:
        await gw.rpc('SendMessage', send_params())

    assert [c.kwargs['attributes'] for c in add.call_args_list] == [
        {
            'http.method': 'POST',
            'http.route': PATH,
            'http.status_code': 200,
            'route.name': 'agents',
            'model_name': None,
        }
    ]


async def test_the_route_context_is_set_while_the_request_is_served():
    """The per-route log filter reads it: A2A log lines carry their route."""
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        config = current_route_config_ctx.get()
        seen.append(config.route_name if config is not None else None)
        return httpx.Response(200, json={'jsonrpc': '2.0', 'id': 1, 'result': {}})

    gateway = agent_answering(handler)
    async with gateway.client:
        await gateway.rpc('ListTasks', {})

    assert seen == ['agents']
    assert current_route_config_ctx.get() is None


async def test_authentication_runs_in_the_auth_api_key_span(
    gw: Gateway, span_collector: Any
):
    span_collector.spans.clear()
    span_collector.on = True
    try:
        await gw.rpc('SendMessage', send_params())
    finally:
        span_collector.on = False

    names = {span.context.span_id: span.name for span in span_collector.spans}
    tree = [
        (span.name, names.get(span.parent.span_id) if span.parent else None)
        for span in span_collector.spans
    ]
    assert ('auth_api_key.task', 'a2a_request.workflow') in tree


# ---------------------------------------------------------------------------
# Proxy
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ('header', 'value'),
    [
        pytest.param('a2a-version', '1.0', id='a2a-version'),
        pytest.param('x-rb-a2a-hops', '1', id='hops'),
        pytest.param('x-agent-key', 'agent-secret', id='static-header'),
    ],
)
async def test_a_call_reaches_the_agent_with_its_headers(
    gw: Gateway, header: str, value: str
):
    await gw.create_task()

    _, _, upstream_headers = gw.fake.calls[-1]
    assert upstream_headers[header] == value


async def test_the_gateway_key_never_reaches_the_agent(gw: Gateway):
    await gw.create_task()

    _, _, upstream_headers = gw.fake.calls[-1]
    assert 'authorization' not in upstream_headers


async def test_a_created_task_is_listed_for_the_key_that_created_it(gw: Gateway):
    task_id = await gw.create_task()

    [row] = gw.dao.rows.values()
    assert await gw.tasks() == [
        {
            'id': task_id,
            'agent': 'indexer',
            'context_id': gw.fake.tasks[task_id]['contextId'],
            'state': 'TASK_STATE_WORKING',
            'hops': 1,
            'created_at': row.created_at.isoformat(),
            'updated_at': row.updated_at.isoformat(),
        }
    ]


async def test_a_created_task_is_not_listed_for_another_key(gw: Gateway):
    await gw.create_task()

    assert await gw.tasks(OTHER) == []


async def test_a_created_task_is_recorded_under_the_key_and_group(gw: Gateway):
    await gw.create_task()

    [row] = gw.dao.rows.values()
    key = KEYS['key-workflow']
    assert (row.owner_key_uuid, row.owner_group_uuid) == (
        uuid.UUID(key.api_key_uuid),
        uuid.UUID(key.group_uuid),
    )


async def test_a_continuation_updates_the_tasks_state(gw: Gateway):
    task_id = await gw.create_task()

    res = await gw.rpc('SendMessage', send_params(task_id))

    assert res.json()['result']['task']['status']['state'] == 'TASK_STATE_COMPLETED'
    [task] = await gw.tasks()
    assert task['state'] == 'TASK_STATE_COMPLETED'


@pytest.mark.parametrize(
    ('method', 'params'),
    [
        ('GetTask', lambda t: {'id': t}),
        ('CancelTask', lambda t: {'id': t}),
        ('SendMessage', send_params),
        ('GetTaskPushNotificationConfig', lambda t: {'taskId': t, 'id': 'cfg'}),
    ],
)
async def test_any_key_on_the_route_reaches_another_keys_task(
    gw: Gateway, method: str, params: Callable[[str], dict[str, Any]]
):
    """No ownership check: the call is forwarded and answered by the agent,
    and the task stays recorded under the key that created it.
    """
    task_id = await gw.create_task()
    calls_before = len(gw.fake.calls)

    res = await gw.rpc(method, params(task_id), OTHER, rid=7)

    assert res.json()['id'] == 7
    assert len(gw.fake.calls) == calls_before + 1
    assert gw.fake.calls[-1][1] == method
    [row] = gw.dao.rows.values()
    assert row.owner_key_uuid == uuid.UUID(KEYS['key-workflow'].api_key_uuid)


async def test_list_tasks_is_relayed_as_the_agent_answers_it(gw: Gateway):
    mine = await gw.create_task()
    others = (await gw.rpc('SendMessage', send_params(), OTHER)).json()

    result = (await gw.rpc('ListTasks', {})).json()['result']

    assert [t['id'] for t in result['tasks']] == [
        mine,
        others['result']['task']['id'],
    ]
    assert result['totalSize'] == 2


async def test_list_tasks_records_no_task(gw: Gateway):
    """Recording a listed task would make the lister its creator."""
    mine = await gw.create_task()
    others = (await gw.rpc('SendMessage', send_params(), OTHER)).json()

    await gw.rpc('ListTasks', {})

    owners = {row.task_id: row.owner_key_uuid for row in gw.dao.rows.values()}
    assert owners == {
        mine: uuid.UUID(KEYS['key-workflow'].api_key_uuid),
        others['result']['task']['id']: uuid.UUID(KEYS['key-other'].api_key_uuid),
    }


async def test_the_hop_header_is_incremented(gw: Gateway):
    await gw.rpc('SendMessage', send_params(), {**WORKFLOW, 'X-RB-A2A-Hops': '2'})

    assert gw.fake.calls[-1][2]['x-rb-a2a-hops'] == '3'


async def test_the_hop_limit_is_enforced(gw: Gateway):
    hops = {**WORKFLOW, 'X-RB-A2A-Hops': '3'}

    res = await gw.rpc('SendMessage', send_params(), hops, rid=9)

    assert res.json() == error(9, -32000, 'A2A hop limit exceeded (max_hops=3)')
    assert gw.fake.calls == []


@pytest.mark.parametrize(
    'hops',
    [
        pytest.param('x', id='not-a-number'),
        # A negative count would let a client reset the chain and bypass the
        # limit.
        pytest.param('-100', id='negative'),
    ],
)
async def test_an_invalid_hop_header_is_an_invalid_request(gw: Gateway, hops: str):
    res = await gw.rpc(
        'SendMessage', send_params(), {**WORKFLOW, 'X-RB-A2A-Hops': hops}
    )

    assert res.json()['error']['code'] == -32600
    assert gw.fake.calls == []


async def test_the_routes_hop_limit_applies():
    gateway = Gateway(agents_route={'a2a_max_hops': 1})
    async with gateway.client:
        res = await gateway.rpc(
            'SendMessage', send_params(), {**WORKFLOW, 'X-RB-A2A-Hops': '1'}
        )

    assert res.json()['error']['message'] == 'A2A hop limit exceeded (max_hops=1)'
    assert gateway.fake.calls == []


async def test_a_body_that_is_not_json_is_a_parse_error(gw: Gateway):
    res = await gw.client.post(
        PATH,
        content=b'{not json',
        headers={**WORKFLOW, 'Content-Type': 'application/json'},
    )

    assert res.json() == error(None, -32700, 'Parse error')
    assert gw.fake.calls == []


async def test_a_body_without_a_method_is_an_invalid_request(gw: Gateway):
    res = await gw.client.post(PATH, json={'jsonrpc': '2.0', 'id': 4}, headers=WORKFLOW)

    assert res.json() == error(4, -32600, 'Invalid Request')
    assert gw.fake.calls == []


async def test_an_unreachable_agent_is_an_internal_error(gw: Gateway):
    res = await gw.rpc('SendMessage', send_params(), rid=3, agent='ghost')

    assert res.status_code == 200
    assert res.json() == error(3, -32603, "Upstream agent 'ghost' unreachable")


async def test_an_answer_is_relayed_as_the_agent_sent_it():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            202,
            content=b'not json-rpc',
            headers={
                'content-type': 'text/plain',
                'a2a-version': '1.0',
                'x-other': 'y',
            },
        )

    gateway = agent_answering(handler)
    async with gateway.client:
        res = await gateway.rpc('SendMessage', send_params())

    assert (res.status_code, res.content) == (202, b'not json-rpc')
    assert res.headers['content-type'].startswith('text/plain')
    assert res.headers['a2a-version'] == '1.0'
    assert 'x-other' not in res.headers


async def test_the_query_string_reaches_the_agent():
    """A2A lets a client name its version in the query string."""
    urls: list[httpx.URL] = []

    def handler(request: httpx.Request) -> httpx.Response:
        urls.append(request.url)
        return httpx.Response(200, json={'jsonrpc': '2.0', 'id': 1, 'result': {}})

    gateway = agent_answering(handler)
    async with gateway.client:
        await gateway.client.post(
            f'{BASE}/agents/indexer?A2A-Version=1.0',
            json=rpc('GetTask', {'id': 't1'}),
            headers=WORKFLOW,
        )

    assert urls[0].params['A2A-Version'] == '1.0'
