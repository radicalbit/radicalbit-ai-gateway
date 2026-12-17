"""The request detail on real ClickHouse (AG-1109, ADR 0010).

One request by its UUID: its `request_event` row (the Outcome), its trace ID
if it left one, and every event it emitted in time order.
"""

import datetime as dt
import uuid

import pytest
from typing_extensions import override

from tests.common.db_integration_ch import DatabaseIntegrationClickhouse
from tests.common.db_mock import (
    TEST_PROJECT_UUID,
    get_sample_event,
    get_sample_otel_span,
    get_sample_request_event,
)

from radicalbit_ai_gateway.db.dao.event_dao import EventDAO
from radicalbit_ai_gateway.db.dao.otel_traces_dao import OtelTracesDAO
from radicalbit_ai_gateway.db.dao.request_event_dao import RequestEventDAO
from radicalbit_ai_gateway.models.request_event_type import RequestStatus, RequestType
from radicalbit_ai_gateway.services.requests_service import RequestsService
from radicalbit_ai_gateway.utils.exceptions import GatewayNotFoundError

PROJECT = TEST_PROJECT_UUID
REQUEST_UUID_ATTR = 'traceloop.association.properties.request_uuid'
T0 = dt.datetime(2026, 3, 10, 12, 0, 0, tzinfo=dt.timezone.utc)


def _request(request_uuid, timestamp=T0, **kwargs):
    return get_sample_request_event(
        request_uuid=request_uuid,
        timestamp=timestamp,
        project_uuid=PROJECT,
        **kwargs,
    )


def _event(request_uuid, event_type, timestamp=T0, **kwargs):
    return get_sample_event(
        request_uuid=request_uuid,
        event_type=event_type,
        timestamp=timestamp,
        project_uuid=PROJECT,
        **kwargs,
    )


class TestRequestDetailIntegration(DatabaseIntegrationClickhouse):
    @override
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.service = RequestsService(
            request_event_dao=RequestEventDAO(cls.db),
            event_dao=EventDAO(cls.db),
            otel_traces_dao=OtelTracesDAO(cls.db),
        )

    async def test_an_unknown_request_is_not_found(self):
        with pytest.raises(GatewayNotFoundError):
            await self.service.get_request(PROJECT, uuid.uuid4())

    async def test_a_request_of_another_project_is_not_found(self):
        request_uuid = uuid.uuid4()
        self.insert([_request(request_uuid)])

        with pytest.raises(GatewayNotFoundError):
            await self.service.get_request(uuid.uuid4(), request_uuid)

    async def test_a_request_with_no_trace_has_its_outcome_and_a_null_trace_id(self):
        request_uuid = uuid.uuid4()
        key_uuid, group_uuid = uuid.uuid4(), uuid.uuid4()
        self.insert(
            [
                _request(
                    request_uuid,
                    route_name='route-a',
                    api_key_uuid=key_uuid,
                    api_key_name='key-a',
                    group_uuid=group_uuid,
                    group_name='group-a',
                    request_type=RequestType.EMBEDDINGS,
                    request_status=RequestStatus.HANDLED_ERROR,
                    http_status_code=429,
                    duration_ms=12.5,
                    error_type='RateLimitExceededError',
                    error_code='rate_limit_exceeded',
                    tags=['team=a'],
                )
            ]
        )

        detail = await self.service.get_request(PROJECT, request_uuid)

        assert detail.request_uuid == request_uuid
        assert detail.trace_id is None
        assert detail.route_name == 'route-a'
        assert detail.request_type == RequestType.EMBEDDINGS
        assert detail.tags == ['team=a']
        assert detail.group_uuid == group_uuid
        assert detail.group_name == 'group-a'
        assert detail.api_key_uuid == key_uuid
        assert detail.api_key_name == 'key-a'
        assert detail.request_status == RequestStatus.HANDLED_ERROR
        assert detail.http_status_code == 429
        assert detail.error_type == 'RateLimitExceededError'
        assert detail.error_code == 'rate_limit_exceeded'
        assert detail.duration_ms == 12.5
        assert detail.created_at == int(T0.timestamp())
        assert detail.total_tokens == 0
        assert detail.cost == 0.0
        assert detail.events == []

    async def test_tokens_and_cost_include_judges_and_exclude_cache_tokens(self):
        request_uuid = uuid.uuid4()
        self.insert([_request(request_uuid)])
        self.insert(
            [
                _event(request_uuid, 'INPUT_TOKEN_PROCESSED', value=10, cost=0.1),
                _event(request_uuid, 'OUTPUT_TOKEN_PROCESSED', value=20, cost=0.2),
                _event(
                    request_uuid,
                    'INPUT_TOKEN_PROCESSED',
                    value=3,
                    cost=0.03,
                    is_judge=True,
                ),
                _event(request_uuid, 'CACHE_INPUT_TOKENS', value=100, cost=1.0),
                _event(request_uuid, 'CACHE_OUTPUT_TOKENS', value=100, cost=1.0),
            ]
        )

        detail = await self.service.get_request(PROJECT, request_uuid)

        assert detail.total_tokens == 33
        assert detail.cost == pytest.approx(0.33)

    async def test_events_come_in_time_order_with_their_columns(self):
        request_uuid = uuid.uuid4()
        at = lambda ms: T0 - dt.timedelta(milliseconds=ms)  # noqa: E731
        self.insert([_request(request_uuid)])
        # Inserted out of order on purpose.
        self.insert(
            [
                _event(
                    request_uuid,
                    'OUTPUT_TOKEN_PROCESSED',
                    timestamp=at(10),
                    value=20,
                    cost=0.002,
                    model_id='gpt-4o',
                ),
                _event(
                    request_uuid,
                    'MODEL_INVOCATION',
                    timestamp=at(300),
                    model_id='gpt-4o',
                    model_type='chat',
                ),
                _event(
                    request_uuid,
                    'INPUT_TOKEN_PROCESSED',
                    timestamp=at(20),
                    value=30,
                    cost=0.003,
                    model_id='gpt-4o',
                    is_judge=True,
                ),
                _event(
                    request_uuid,
                    'FALLBACK',
                    timestamp=at(200),
                    target='gpt-4o',
                    fallback='claude',
                ),
                # Another request, and the same request UUID in another project
                _event(uuid.uuid4(), 'MODEL_INVOCATION', timestamp=at(250)),
                get_sample_event(
                    request_uuid=request_uuid,
                    event_type='CACHE_HIT',
                    timestamp=at(250),
                    project_uuid=uuid.uuid4(),
                ),
            ]
        )
        self.insert(
            [
                get_sample_otel_span(
                    timestamp=at(400),
                    trace_id='trace-a',
                    span_id='root-a',
                    span_name='chat_completions.workflow',
                    span_attributes={REQUEST_UUID_ATTR: str(request_uuid)},
                )
            ]
        )

        detail = await self.service.get_request(PROJECT, request_uuid)

        assert detail.trace_id == 'trace-a'
        assert [e.event_type for e in detail.events] == [
            'MODEL_INVOCATION',
            'FALLBACK',
            'INPUT_TOKEN_PROCESSED',
            'OUTPUT_TOKEN_PROCESSED',
        ]
        invocation, fallback, input_tokens, output_tokens = detail.events
        assert invocation.timestamp == at(300)
        assert invocation.model_id == 'gpt-4o'
        assert invocation.model_type == 'chat'
        assert fallback.target == 'gpt-4o'
        assert fallback.fallback == 'claude'
        assert fallback.attributes == {'target': 'gpt-4o', 'fallback': 'claude'}
        assert input_tokens.value == 30
        assert input_tokens.cost == 0.003
        assert input_tokens.is_judge is True
        assert output_tokens.value == 20
        assert output_tokens.cost == 0.002
        assert not any(e.blocking for e in detail.events)

    async def test_only_block_guardrails_and_limit_events_are_blocking(self):
        request_uuid = uuid.uuid4()
        self.insert([_request(request_uuid)])
        cases = [
            ('GUARDRAIL', 'BLOCK', True),
            ('GUARDRAIL', 'WARN', False),
            ('GUARDRAIL', 'SOFT_BLOCK', False),
            ('RATE_LIMIT', '', True),
            ('TOKEN_INPUT_LIMIT', '', True),
            ('CREDENTIAL_BUDGET_LIMIT', '', True),
            ('PROJECT_BUDGET_LIMIT', '', True),
            ('LIMIT_THRESHOLD', '', False),
            ('MCP_INVOCATION', '', False),
            ('CACHE_HIT', '', False),
        ]
        self.insert(
            [
                _event(
                    request_uuid,
                    event_type,
                    timestamp=T0 - dt.timedelta(seconds=len(cases) - i),
                    behavior=behavior,
                )
                for i, (event_type, behavior, _) in enumerate(cases)
            ]
        )

        detail = await self.service.get_request(PROJECT, request_uuid)

        assert [
            (e.event_type, e.guardrail_behavior or '', e.blocking)
            for e in detail.events
        ] == cases

    async def test_an_a2a_invocation_carries_its_columns(self):
        request_uuid = uuid.uuid4()
        self.insert([_request(request_uuid, request_type=RequestType.A2A)])
        self.insert(
            [
                _event(
                    request_uuid,
                    'A2A_INVOCATION',
                    a2a_method='GetTask',
                    a2a_agent='indexer',
                    a2a_task_id='task-1',
                    a2a_context_id='ctx-1',
                    a2a_state='TASK_STATE_WORKING',
                    a2a_hops=2,
                    a2a_denied='hop_limit',
                )
            ]
        )

        detail = await self.service.get_request(PROJECT, request_uuid)

        assert detail.request_type == RequestType.A2A
        [event] = detail.events
        assert (
            event.a2a_method,
            event.a2a_agent,
            event.a2a_task_id,
            event.a2a_context_id,
            event.a2a_state,
            event.a2a_hops,
            event.a2a_denied,
        ) == (
            'GetTask',
            'indexer',
            'task-1',
            'ctx-1',
            'TASK_STATE_WORKING',
            2,
            'hop_limit',
        )
        assert event.blocking is False

    async def test_a_non_a2a_event_has_no_a2a_fields(self):
        request_uuid = uuid.uuid4()
        self.insert([_request(request_uuid)])
        self.insert([_event(request_uuid, 'MCP_INVOCATION')])

        [event] = (await self.service.get_request(PROJECT, request_uuid)).events

        assert (event.a2a_method, event.a2a_denied, event.a2a_hops) == (None, None, 0)

    async def test_guardrail_parameters_are_never_returned(self):
        request_uuid = uuid.uuid4()
        self.insert([_request(request_uuid)])
        self.insert(
            [
                _event(
                    request_uuid,
                    'GUARDRAIL',
                    name='pii',
                    type='presidio',
                    where='input',
                    behavior='BLOCK',
                    parameters="{'secret_pattern': 'sk-.*'}",
                )
            ]
        )

        detail = await self.service.get_request(PROJECT, request_uuid)

        [guardrail] = detail.events
        assert guardrail.guardrail_name == 'pii'
        assert guardrail.attributes == {
            'name': 'pii',
            'type': 'presidio',
            'where': 'input',
            'behavior': 'BLOCK',
        }
        body = detail.model_dump_json(by_alias=True)
        assert 'parameters' not in body.lower()
        assert 'guardrailParams' not in body
        assert 'secret_pattern' not in body

    async def test_events_of_a_request_that_crossed_midnight_are_listed(self):
        # request_event is written when the request ends, its events before.
        just_after = dt.datetime(2026, 3, 10, 0, 0, 5, tzinfo=dt.UTC)
        just_before = dt.datetime(2026, 3, 9, 23, 59, 58, tzinfo=dt.UTC)
        request_uuid = uuid.uuid4()
        self.insert([_request(request_uuid, timestamp=just_after)])
        self.insert(
            [
                _event(request_uuid, 'OUTPUT_TOKEN_PROCESSED', timestamp=just_after),
                _event(request_uuid, 'MODEL_INVOCATION', timestamp=just_before),
            ]
        )
        self.insert(
            [
                get_sample_otel_span(
                    timestamp=just_before,
                    trace_id='trace-x',
                    span_id='root-x',
                    span_name='chat_completions.workflow',
                    span_attributes={REQUEST_UUID_ATTR: str(request_uuid)},
                )
            ]
        )

        detail = await self.service.get_request(PROJECT, request_uuid)

        assert detail.trace_id == 'trace-x'
        assert [e.event_type for e in detail.events] == [
            'MODEL_INVOCATION',
            'OUTPUT_TOKEN_PROCESSED',
        ]

    async def test_events_outside_the_request_date_window_are_not_listed(self):
        request_uuid = uuid.uuid4()
        self.insert([_request(request_uuid, timestamp=T0)])
        self.insert(
            [
                _event(request_uuid, 'MODEL_INVOCATION', timestamp=T0),
                _event(
                    request_uuid,
                    'FALLBACK',
                    timestamp=T0 - dt.timedelta(days=2),
                ),
                _event(
                    request_uuid,
                    'CACHE_HIT',
                    timestamp=T0 + dt.timedelta(days=1),
                ),
            ]
        )

        detail = await self.service.get_request(PROJECT, request_uuid)

        assert [e.event_type for e in detail.events] == ['MODEL_INVOCATION']
