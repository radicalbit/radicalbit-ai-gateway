import datetime as dt
import unittest
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

from fastapi_pagination import Page, Params
import pytest
from typing_extensions import override

from radicalbit_ai_gateway.db.dao.otel_traces_dao import OtelTracesDAO
from radicalbit_ai_gateway.db.models.trace import (
    CategoryLatencies,
    CategorySpanLatencies,
    SpanLatencies,
    SpanRecord,
    SpanStats,
    TraceLatencies,
    TracesChartDataPoint,
)
from radicalbit_ai_gateway.models.request_event_type import RequestType
from radicalbit_ai_gateway.models.trace_dto import (
    GroupedSpanLatenciesDTO,
    LatenciesDTO,
    SpanDTO,
    SpanLatenciesDTO,
    SpanStatus,
    TraceDTO,
    TracesChartDataDTO,
    TraceStatus,
)
from radicalbit_ai_gateway.services.group_service import GroupService
from radicalbit_ai_gateway.services.key_service import KeyService
from radicalbit_ai_gateway.services.tracing_service import TracingService
from radicalbit_ai_gateway.utils.exceptions import GatewayNotFoundError

PROJECT_UUID = UUID('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa')


class TracingServiceTest(unittest.IsolatedAsyncioTestCase):
    @override
    def setUp(self):
        self.otel_traces_dao = MagicMock(spec_set=OtelTracesDAO)
        self.key_service = MagicMock(spec_set=KeyService)
        self.group_service = MagicMock(spec_set=GroupService)
        self.tracing_service = TracingService(
            otel_traces_dao=self.otel_traces_dao,
            key_service=self.key_service,
            group_service=self.group_service,
        )
        # Default: name resolution returns names for common test UUIDs
        self.key_service.get_names_by_uuids.return_value = {
            UUID('660e8400-e29b-41d4-a716-446655440003'): 'test-key',
            UUID('660e8400-e29b-41d4-a716-446655440004'): 'my-key',
        }
        self.group_service.get_names_by_uuids.return_value = {
            UUID('550e8400-e29b-41d4-a716-446655440003'): 'test-group',
            UUID('550e8400-e29b-41d4-a716-446655440004'): 'my-group',
        }

    async def test_get_traces_chart_data(self):
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_traces_chart_data = AsyncMock(
            return_value=[
                TracesChartDataPoint(
                    bucket=base_time, trace_status='success', total_requests=7
                ),
                TracesChartDataPoint(
                    bucket=base_time, trace_status='error', total_requests=1
                ),
            ]
        )

        _from = base_time
        _to = base_time + dt.timedelta(hours=1)

        res = await self.tracing_service.get_traces_chart_data(
            project_uuid=PROJECT_UUID,
            route_names=['rb-gateway'],
            _from=_from,
            _to=_to,
            granularity='hours',
        )

        assert isinstance(res, TracesChartDataDTO)
        assert res.granularity == 'hours'
        assert len(res.timestamp) == 2
        assert res.total == 8
        series = {s.name: s.data for s in res.data}
        assert series['success'][0] == 7.0
        assert series['warning'][0] == 0.0
        assert series['error'][0] == 1.0

    async def test_get_traces_chart_data_empty(self):
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_traces_chart_data = AsyncMock(return_value=[])

        res = await self.tracing_service.get_traces_chart_data(
            project_uuid=PROJECT_UUID,
            route_names=None,
            _from=base_time,
            _to=base_time + dt.timedelta(hours=2),
            granularity='hours',
        )

        assert res == TracesChartDataDTO(
            granularity='hours', timestamp=[], data=[], total=0
        )

    async def test_get_traces_chart_data_merges_error_statuses(self):
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_traces_chart_data = AsyncMock(
            return_value=[
                TracesChartDataPoint(
                    bucket=base_time, trace_status='success', total_requests=5
                ),
                TracesChartDataPoint(
                    bucket=base_time, trace_status='error', total_requests=2
                ),
                TracesChartDataPoint(
                    bucket=base_time, trace_status='success', total_requests=3
                ),
            ]
        )

        _from = base_time
        _to = base_time + dt.timedelta(hours=0)

        res = await self.tracing_service.get_traces_chart_data(
            project_uuid=PROJECT_UUID,
            route_names=None,
            _from=_from,
            _to=_to,
            granularity='hours',
        )

        series = {s.name: s.data for s in res.data}
        assert res.total == 10
        assert series['success'][0] == 8.0  # success(5) + success(3)
        assert series['warning'][0] == 0.0
        assert series['error'][0] == 2.0

    async def test_get_latencies(self):
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_latencies = AsyncMock(
            return_value=TraceLatencies(p50=100.0, p90=200.0, p95=250.0, p99=400.0)
        )

        res = await self.tracing_service.get_latencies(
            project_uuid=PROJECT_UUID,
            route_names=['route-a'],
            _from=base_time,
            _to=base_time + dt.timedelta(hours=1),
        )

        assert isinstance(res, LatenciesDTO)
        assert res.p50 == 100.0
        assert res.p90 == 200.0
        assert res.p95 == 250.0
        assert res.p99 == 400.0

    async def test_get_span_latencies(self):
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_span_latencies = AsyncMock(
            return_value=[
                SpanLatencies(
                    span_name='invoke', p50=100.0, p90=200.0, p95=250.0, p99=400.0
                ),
                SpanLatencies(
                    span_name='set_cached_response',
                    p50=10.0,
                    p90=20.0,
                    p95=25.0,
                    p99=40.0,
                ),
            ]
        )

        res = await self.tracing_service.get_span_latencies(
            project_uuid=PROJECT_UUID,
            route_names=['route-a'],
            _from=base_time,
            _to=base_time + dt.timedelta(hours=1),
        )

        assert isinstance(res, SpanLatenciesDTO)
        assert len(res.data) == 2
        invoke = next(s for s in res.data if s.span_name == 'invoke')
        assert invoke.p50 == 100.0
        assert invoke.p90 == 200.0
        assert invoke.p95 == 250.0
        assert invoke.p99 == 400.0

    # --- get_grouped_span_latencies tests ---

    async def test_get_grouped_span_latencies(self):
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_category_latencies = AsyncMock(
            return_value=[
                CategoryLatencies(
                    category='invocation',
                    p50=100.0,
                    p90=200.0,
                    p95=250.0,
                    p99=400.0,
                ),
                CategoryLatencies(
                    category='cache', p50=10.0, p90=20.0, p95=25.0, p99=40.0
                ),
            ]
        )
        self.otel_traces_dao.get_category_span_latencies = AsyncMock(
            return_value=[
                CategorySpanLatencies(
                    category='invocation',
                    span_name='invoke_openai',
                    p50=90.0,
                    p90=180.0,
                    p95=230.0,
                    p99=380.0,
                ),
                CategorySpanLatencies(
                    category='invocation',
                    span_name='invoke_anthropic',
                    p50=110.0,
                    p90=220.0,
                    p95=270.0,
                    p99=420.0,
                ),
                CategorySpanLatencies(
                    category='cache',
                    span_name='get_cached_response',
                    p50=5.0,
                    p90=10.0,
                    p95=15.0,
                    p99=20.0,
                ),
            ]
        )

        res = await self.tracing_service.get_grouped_span_latencies(
            project_uuid=PROJECT_UUID,
            route_names=['route-a'],
            _from=base_time,
            _to=base_time + dt.timedelta(hours=1),
        )

        assert isinstance(res, GroupedSpanLatenciesDTO)
        assert len(res.data) == 2

        invocation = next(c for c in res.data if c.category == 'invocation')
        assert invocation.p50 == 100.0
        assert len(invocation.spans) == 2
        span_names = {s.span_name for s in invocation.spans}
        assert span_names == {'invoke_openai', 'invoke_anthropic'}

        cache = next(c for c in res.data if c.category == 'cache')
        assert cache.p50 == 10.0
        assert len(cache.spans) == 1
        assert cache.spans[0].span_name == 'get_cached_response'

    async def test_get_grouped_span_latencies_empty(self):
        self.otel_traces_dao.get_category_latencies = AsyncMock(return_value=[])
        self.otel_traces_dao.get_category_span_latencies = AsyncMock(return_value=[])

        res = await self.tracing_service.get_grouped_span_latencies(
            project_uuid=PROJECT_UUID,
            route_names=None,
            _from=None,
            _to=None,
        )

        assert isinstance(res, GroupedSpanLatenciesDTO)
        assert res.data == []

    async def test_get_grouped_span_latencies_with_others(self):
        self.otel_traces_dao.get_category_latencies = AsyncMock(return_value=[])
        self.otel_traces_dao.get_category_span_latencies = AsyncMock(return_value=[])

        await self.tracing_service.get_grouped_span_latencies(
            project_uuid=PROJECT_UUID,
            route_names=None,
            _from=None,
            _to=None,
            include_others=True,
        )

        cat_call = self.otel_traces_dao.get_category_latencies.call_args
        span_call = self.otel_traces_dao.get_category_span_latencies.call_args
        assert cat_call.args[4] is True  # include_others
        assert span_call.args[4] is True  # include_others

    # --- get_trace_by_id tests ---

    async def test_get_trace_by_id_not_found(self):
        """Test that GatewayNotFoundError is raised when trace not found."""
        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(return_value=[])

        with pytest.raises(GatewayNotFoundError):
            await self.tracing_service.get_trace_by_id(
                PROJECT_UUID, 'nonexistent-trace'
            )

    async def test_get_trace_by_id_single_span(self):
        """Test retrieving a trace with a single span."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        request_uuid = '12345678-1234-5678-1234-567812345678'
        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(
            return_value=[
                SpanRecord(
                    timestamp=base_time,
                    trace_id='trace-123',
                    request_uuid=request_uuid,
                    span_id='span-1',
                    span_name='invoke',
                    service_name='ai-gateway',
                    duration=100_000_000,
                    status_code='Unset',
                    parent_span_id='',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                )
            ]
        )

        result = await self.tracing_service.get_trace_by_id(PROJECT_UUID, 'trace-123')

        assert isinstance(result, TraceDTO)
        assert result.trace_id == 'trace-123'
        assert result.request_uuid == UUID('12345678-1234-5678-1234-567812345678')
        assert result.root_span_id == 'span-1'
        assert result.trace_status == TraceStatus.SUCCESS

    async def test_get_trace_by_id_includes_tags(self):
        """TraceDTO.tags comes straight from the root span's parsed tags."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(
            return_value=[
                SpanRecord(
                    timestamp=base_time,
                    trace_id='trace-tags',
                    request_uuid='',
                    span_id='span-1',
                    span_name='invoke',
                    service_name='ai-gateway',
                    duration=100_000_000,
                    status_code='Unset',
                    parent_span_id='',
                    route_name='test-route',
                    api_key_uuid='',
                    api_key_name='',
                    group_uuid='',
                    group_name='',
                    tags=['env=prod', 'cost_center=retail'],
                )
            ]
        )

        result = await self.tracing_service.get_trace_by_id(PROJECT_UUID, 'trace-tags')

        assert result.tags == ['env=prod', 'cost_center=retail']

    async def test_get_trace_by_id_includes_request_type(self):
        """TraceDTO.request_type comes from the root span name."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(
            return_value=[
                SpanRecord(
                    timestamp=base_time,
                    trace_id='trace-mcp',
                    request_uuid='',
                    span_id='span-1',
                    span_name='mcp_request.workflow',
                    service_name='ai-gateway',
                    duration=100_000_000,
                    status_code='Unset',
                    parent_span_id='',
                    route_name='test-route',
                    api_key_uuid='',
                    api_key_name='',
                    group_uuid='',
                    group_name='',
                )
            ]
        )

        result = await self.tracing_service.get_trace_by_id(PROJECT_UUID, 'trace-mcp')

        assert result.request_type == RequestType.MCP

    async def test_get_trace_by_id_single_span_no_request_uuid(self):
        """Test retrieving a trace without request_uuid."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(
            return_value=[
                SpanRecord(
                    timestamp=base_time,
                    trace_id='trace-no-uuid',
                    request_uuid='',
                    span_id='span-1',
                    span_name='invoke',
                    service_name='ai-gateway',
                    duration=100_000_000,
                    status_code='Unset',
                    parent_span_id='',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                )
            ]
        )

        result = await self.tracing_service.get_trace_by_id(
            PROJECT_UUID, 'trace-no-uuid'
        )

        assert result.request_uuid is None
        assert result.total_spans == 1
        assert result.duration_ms == 100.0
        assert result.error_count == 0
        assert result.created_at == int(base_time.timestamp())
        assert result.latest_span_ts == int(base_time.timestamp())
        assert result.output_tokens == 0
        assert result.input_tokens == 0
        assert result.total_tokens == 0
        assert result.route_name == 'test-route'
        assert result.api_key_uuid == UUID('660e8400-e29b-41d4-a716-446655440003')
        assert result.api_key_name == 'test-key'
        assert result.group_uuid == UUID('550e8400-e29b-41d4-a716-446655440003')
        assert result.group_name == 'test-group'
        assert result.tree is not None
        assert result.tree.span_id == 'span-1'

    async def test_get_trace_by_id_with_hierarchy(self):
        """Test building hierarchical tree from multiple spans."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        request_uuid = '12345678-1234-5678-1234-567812345678'
        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(
            return_value=[
                SpanRecord(
                    timestamp=base_time,
                    trace_id='trace-hierarchy',
                    request_uuid=request_uuid,
                    span_id='span-root',
                    span_name='request',
                    service_name='ai-gateway',
                    duration=200_000_000,
                    status_code='Unset',
                    parent_span_id='',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                ),
                SpanRecord(
                    timestamp=base_time + dt.timedelta(milliseconds=10),
                    trace_id='trace-hierarchy',
                    request_uuid=request_uuid,
                    span_id='span-child',
                    span_name='process',
                    service_name='ai-gateway',
                    duration=180_000_000,
                    status_code='Unset',
                    parent_span_id='span-root',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                ),
                SpanRecord(
                    timestamp=base_time + dt.timedelta(milliseconds=20),
                    trace_id='trace-hierarchy',
                    request_uuid=request_uuid,
                    span_id='span-grandchild',
                    span_name='llm_call',
                    service_name='ai-gateway',
                    duration=100_000_000,
                    status_code='Unset',
                    parent_span_id='span-child',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                ),
            ]
        )

        result = await self.tracing_service.get_trace_by_id(
            PROJECT_UUID, 'trace-hierarchy'
        )

        assert result.total_spans == 3
        assert result.root_span_id == 'span-root'
        assert result.trace_status == TraceStatus.SUCCESS
        # Verify tree structure
        assert result.tree is not None
        assert result.tree.span_id == 'span-root'
        assert len(result.tree.children) == 1
        child = result.tree.children[0]
        assert child.span_id == 'span-child'
        assert len(child.children) == 1
        grandchild = child.children[0]
        assert grandchild.span_id == 'span-grandchild'
        assert grandchild.children == []

    async def test_tree_nodes_carry_their_category_and_kind(self):
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)

        def span(span_id, parent, category='', kind=''):
            return SpanRecord(
                timestamp=base_time,
                trace_id='trace-123',
                request_uuid='12345678-1234-5678-1234-567812345678',
                span_id=span_id,
                span_name=span_id,
                service_name='ai-gateway',
                duration=1_000_000,
                status_code='Unset',
                parent_span_id=parent,
                route_name='test-route',
                api_key_uuid='',
                api_key_name='',
                group_uuid='',
                group_name='',
                operation_category=category,
                span_kind=kind,
            )

        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(
            return_value=[
                span('root', '', 'endpoint', 'workflow'),
                span('auth', 'root', 'auth', 'task'),
                span('invoke', 'root', 'invocation', 'task'),
                span('bare', 'root'),
            ]
        )
        # The DAO mock is shared by the class: start this one clean.
        self.otel_traces_dao.get_span_by_trace_and_span_id = AsyncMock()

        tree = (
            await self.tracing_service.get_trace_by_id(PROJECT_UUID, 'trace-123')
        ).tree

        assert tree is not None
        assert (tree.operation_category, tree.span_kind) == ('endpoint', 'workflow')
        children = {c.span_id: c for c in tree.children}
        assert children['auth'].operation_category == 'auth'
        assert children['invoke'].operation_category == 'invocation'
        assert children['invoke'].span_kind == 'task'
        # A span with no such attribute answers None, not an empty string.
        assert children['bare'].operation_category is None
        assert children['bare'].span_kind is None
        # Both fields come with the spans already read: no query per span.
        self.otel_traces_dao.get_spans_by_trace_id.assert_called_once()
        self.otel_traces_dao.get_span_by_trace_and_span_id.assert_not_called()

    async def _tree_of(self, *spans: SpanRecord):
        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(return_value=list(spans))
        return (
            await self.tracing_service.get_trace_by_id(PROJECT_UUID, 'trace-123')
        ).tree

    @staticmethod
    def _named_span(
        span_id: str,
        parent: str,
        span_name: str,
        status_code: str = 'Unset',
        gen_ai_provider: str = '',
        fallback_triggered: bool = False,
    ) -> SpanRecord:
        return SpanRecord(
            timestamp=dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc),
            trace_id='trace-123',
            request_uuid='12345678-1234-5678-1234-567812345678',
            span_id=span_id,
            span_name=span_name,
            service_name='ai-gateway',
            duration=1_000_000,
            parent_span_id=parent,
            route_name='test-route',
            api_key_uuid='',
            api_key_name='',
            group_uuid='',
            group_name='',
            status_code=status_code,
            gen_ai_provider=gen_ai_provider,
            fallback_triggered=fallback_triggered,
        )

    async def test_tree_nodes_carry_a_readable_label(self):
        span = self._named_span

        tree = await self._tree_of(
            span('root', '', 'decision_model.workflow'),
            span('auth', 'root', 'auth_api_key.task'),
            span('decide', 'root', 'decide.task'),
        )

        assert tree.label == 'Decision request'
        children = {c.span_id: c for c in tree.children}
        assert children['auth'].label == 'Authenticate credential'
        assert children['decide'].label == 'Decide'
        # The raw span name stays on the node, next to the label.
        assert children['auth'].span_name == 'auth_api_key.task'
        assert tree.model_dump(by_alias=True)['label'] == 'Decision request'

    async def test_a_span_with_an_unknown_name_has_no_label(self):
        span = self._named_span

        tree = await self._tree_of(
            span('root', '', 'chat_completions.workflow'),
            span('new', 'root', 'brand_new_step.task'),
            # The whole name must match, with or without one .workflow / .task
            # suffix. So a bare `decide` gets a label, a doubled or other
            # suffix does not.
            span('bare', 'root', 'decide'),
            span('odd', 'root', 'decide.task.task'),
            span('other-suffix', 'root', 'decide.agent'),
        )

        assert tree.label == 'Chat request'
        children = {c.span_id: c for c in tree.children}
        assert children['new'].label is None
        assert children['bare'].label == 'Decide'
        assert children['odd'].label is None
        assert children['other-suffix'].label is None
        assert children['new'].model_dump(by_alias=True)['label'] is None

    async def test_span_labels_follow_the_agreed_table(self):
        # From the AG-1166 starting table, then the Span naming board for the
        # names the ticket does not list.
        expected = {
            'decision_model.workflow': 'Decision request',
            'chat_completions.workflow': 'Chat request',
            'auth_api_key.task': 'Authenticate credential',
            'check_route_access.task': 'Check route access',
            'select_model.task': 'Select model',
            'run_preprocessing.workflow': 'Preprocess request',
            'apply_check_guardrails.workflow': 'Guardrail checks',
            'apply_output_guardrails.workflow': 'Output guardrails',
            'check_regex.task': 'Regex guardrail',
            'check_contains.task': 'Contains guardrail',
            'check_starts_with.task': 'Starts-with guardrail',
            'check_ends_with.task': 'Ends-with guardrail',
            'presidio_analyzer.task': 'PII detection',
            'redact_presidio.task': 'PII redaction',
            'check_judge.task': 'LLM judge guardrail',
            'check_decision_judge.task': 'Decision judge guardrail',
            'check_guardrails_ai.task': 'Guardrails AI check',
            'get_semantic_cache.task': 'Cache lookup',
            'get_exact_cache.task': 'Cache lookup',
            'set_semantic_cache.task': 'Cache store',
            'set_exact_cache.task': 'Cache store',
            'llm_complete.task': 'Call model',
            'llm_stream.task': 'Stream from model',
            'llm_embed.task': 'Embed with model',
            'llm_transcribe.task': 'Transcribe with model',
            'decide.task': 'Decide',
            'select_embedding_model.task': 'Select embedding model',
            'select_transcription_model.task': 'Select transcription model',
            'apply_redact_guardrails.workflow': 'Redaction',
            'llm_complete_responses.task': 'Call model (Responses API)',
            'llm_complete_messages.task': 'Call model (Messages API)',
            'stream_with_output_guardrails.workflow': 'Stream with output guardrails',
            'mcp_tools_call.task': 'MCP tool call',
            'mcp_upstream_call_tool.task': 'Upstream tool call',
            'responses.workflow': 'Responses request',
            'messages.workflow': 'Messages request',
            'embeddings.workflow': 'Embeddings request',
            'audio_transcriptions.workflow': 'Transcription request',
            'mcp_request.workflow': 'MCP request',
            'check_limiters.task': 'Check limits',
            'check_embedding_limiters.task': 'Check limits',
            'get_in_memory_cache.task': 'Cache lookup',
            'set_in_memory_cache.task': 'Cache store',
            'llm_stream_responses.task': 'Stream from model (Responses API)',
            'llm_stream_messages.task': 'Stream from model (Messages API)',
            'llm_transcribe_stream.task': 'Stream transcription from model',
            'apply_responses_output_guardrails.workflow': 'Output guardrails (Responses API)',
            'apply_messages_output_guardrails.workflow': 'Output guardrails (Messages API)',
            'mcp_initialize.task': 'MCP initialize',
            'mcp_tools_list.task': 'MCP list tools',
            'mcp_prompts_list.task': 'MCP list prompts',
            'mcp_prompts_get.task': 'MCP get prompt',
            'mcp_resources_list.task': 'MCP list resources',
            'mcp_resources_read.task': 'MCP read resource',
            'mcp_upstream_list_tools.task': 'Upstream list tools',
            'mcp_upstream_list_prompts.task': 'Upstream list prompts',
            'mcp_upstream_get_prompt.task': 'Upstream get prompt',
            'mcp_upstream_list_resources.task': 'Upstream list resources',
            'mcp_upstream_read_resource.task': 'Upstream read resource',
        }
        span = self._named_span

        tree = await self._tree_of(
            span('root', '', 'root'),
            *(span(name, 'root', name) for name in expected),
        )

        assert {c.span_name: c.label for c in tree.children} == expected

    async def test_cache_limit_and_project_limit_spans_are_labelled(self):
        expected = {
            'lookup_cache.task': 'Check cache',
            'lookup_responses_cache.task': 'Check cache',
            'lookup_messages_cache.task': 'Check cache',
            'get_cached_response.task': 'Read cached response',
            'generate_semantic_cache_embedding.task': 'Embed for semantic cache',
            'set_cached_response.task': 'Store response in cache',
            'set_cached_stream_response.task': 'Store streamed response in cache',
            'load_project_limits.task': 'Load project limits',
            'check_request_rate.task': 'Request rate limit',
            'check_token_input_limit.task': 'Input token limit',
            'check_token_input_room.task': 'Input token limit',
            'check_token_output_limit.task': 'Output token limit',
            'check_budget_limit.task': 'Budget limit',
            'check_audio_duration_limit.task': 'Audio duration limit',
        }
        span = self._named_span

        tree = await self._tree_of(
            span('root', '', 'root'),
            *(span(name, 'root', name) for name in expected),
        )

        assert {c.span_name: c.label for c in tree.children} == expected

    async def test_a_preprocessing_plugin_span_is_labelled_with_its_key(self):
        span = self._named_span

        tree = await self._tree_of(
            span('root', '', 'root'),
            span('plugin', 'root', 'preprocess.pii_mask.task'),
        )

        assert tree.children[0].label == 'Preprocessing plugin: pii_mask'

    async def test_provider_call_spans_are_labelled_by_their_provider(self):
        expected = {
            'ChatOpenAI.chat': ('openai', 'OpenAI request'),
            'AzureChatOpenAI.chat': ('azure.ai.openai', 'Azure OpenAI request'),
            'GatewayDeepSeekChatModel.chat': ('deepseek', 'DeepSeek request'),
            'ChatAnthropic.chat': ('anthropic', 'Anthropic request'),
            'ChatGoogleGenerativeAI.chat': ('gcp.gen_ai', 'Google Gemini request'),
            'ChatMistralAI.chat': ('mistral_ai', 'Mistral AI request'),
            'MockGatewayChatModel.chat': ('mock', 'Mock model request'),
            'SomeNewChatModel.chat': ('unknown', None),
            'NoProvider.chat': ('', None),
        }
        span = self._named_span

        tree = await self._tree_of(
            span('root', '', 'root'),
            *(
                span(name, 'root', name, gen_ai_provider=provider)
                for name, (provider, _) in expected.items()
            ),
        )

        assert {c.span_name: c.label for c in tree.children} == {
            name: label for name, (_, label) in expected.items()
        }

    async def test_tree_nodes_carry_their_status(self):
        span = self._named_span

        tree = await self._tree_of(
            span('root', '', 'decision_model.workflow'),
            span('ok', 'root', 'auth_api_key.task', status_code='Ok'),
            span('unset', 'root', 'check_route_access.task'),
            span('failed', 'root', 'llm_complete.task', status_code='Error'),
            span('fallback', 'root', 'decide.task', fallback_triggered=True),
            span(
                'failed-fallback',
                'root',
                'decide.task',
                status_code='Error',
                fallback_triggered=True,
            ),
        )

        children = {c.span_id: c for c in tree.children}
        assert children['ok'].status == SpanStatus.SUCCESS
        assert children['unset'].status == SpanStatus.SUCCESS
        assert children['failed'].status == SpanStatus.ERROR
        # A fallback answered: the span did its job, but not as planned.
        assert children['fallback'].status == SpanStatus.WARNING
        # A failed span is in error, fallback or not.
        assert children['failed-fallback'].status == SpanStatus.ERROR
        # The status is the span's own: a failed child does not change its parent.
        assert tree.status == SpanStatus.SUCCESS
        assert children['fallback'].model_dump(by_alias=True, mode='json')[
            'status'
        ] == ('warning')

    async def test_tree_nodes_carry_their_start_offset_from_the_root(self):
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)

        def span(span_id, parent, offset_ms, duration_ms):
            return SpanRecord(
                timestamp=base_time + dt.timedelta(milliseconds=offset_ms),
                trace_id='trace-123',
                request_uuid='12345678-1234-5678-1234-567812345678',
                span_id=span_id,
                span_name=span_id,
                service_name='ai-gateway',
                duration=duration_ms * 1_000_000,
                status_code='Unset',
                parent_span_id=parent,
                route_name='test-route',
                api_key_uuid='',
                api_key_name='',
                group_uuid='',
                group_name='',
            )

        # Two children running in parallel, one grandchild; listed out of order.
        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(
            return_value=[
                span('child-b', 'root', 20.5, 50),
                span('root', '', 0, 100),
                span('grandchild', 'child-a', 15, 5),
                span('child-a', 'root', 10, 50),
            ]
        )

        tree = (
            await self.tracing_service.get_trace_by_id(PROJECT_UUID, 'trace-123')
        ).tree

        assert tree is not None
        assert tree.start_offset_ms == 0
        children = {c.span_id: c for c in tree.children}
        a, b = children['child-a'], children['child-b']
        assert a.start_offset_ms == 10
        assert b.start_offset_ms == 20.5
        # The parallel children overlap: b starts before a ends.
        assert b.start_offset_ms < a.start_offset_ms + a.duration_ms
        assert a.children[0].start_offset_ms == 15
        assert tree.model_dump(by_alias=True)['startOffsetMs'] == 0

    async def test_get_trace_by_id_with_errors(self):
        """Test error count is calculated correctly — root span error gives ERROR."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        request_uuid = '12345678-1234-5678-1234-567812345678'
        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(
            return_value=[
                SpanRecord(
                    timestamp=base_time,
                    trace_id='trace-error',
                    request_uuid=request_uuid,
                    span_id='span-1',
                    span_name='request',
                    service_name='ai-gateway',
                    duration=100_000_000,
                    status_code='ERROR',
                    parent_span_id='',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                ),
                SpanRecord(
                    timestamp=base_time + dt.timedelta(milliseconds=10),
                    trace_id='trace-error',
                    request_uuid=request_uuid,
                    span_id='span-2',
                    span_name='child',
                    service_name='ai-gateway',
                    duration=50_000_000,
                    status_code='ERROR',
                    parent_span_id='span-1',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                ),
                SpanRecord(
                    timestamp=base_time + dt.timedelta(milliseconds=20),
                    trace_id='trace-error',
                    request_uuid=request_uuid,
                    span_id='span-3',
                    span_name='ok_child',
                    service_name='ai-gateway',
                    duration=30_000_000,
                    status_code='Unset',
                    parent_span_id='span-1',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                ),
            ]
        )

        result = await self.tracing_service.get_trace_by_id(PROJECT_UUID, 'trace-error')

        assert result.error_count == 2
        assert result.trace_status == TraceStatus.ERROR

    async def test_get_trace_by_id_duration_calculation(self):
        """Test that duration is calculated from max span duration."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        request_uuid = '12345678-1234-5678-1234-567812345678'
        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(
            return_value=[
                SpanRecord(
                    timestamp=base_time,
                    trace_id='trace-duration',
                    request_uuid=request_uuid,
                    span_id='span-1',
                    span_name='root',
                    service_name='ai-gateway',
                    duration=200_000_000,  # 200ms
                    status_code='Unset',
                    parent_span_id='',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                ),
                SpanRecord(
                    timestamp=base_time + dt.timedelta(milliseconds=10),
                    trace_id='trace-duration',
                    request_uuid=request_uuid,
                    span_id='span-2',
                    span_name='child',
                    service_name='ai-gateway',
                    duration=350_000_000,  # 350ms - this is the max
                    status_code='Unset',
                    parent_span_id='span-1',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                ),
            ]
        )

        result = await self.tracing_service.get_trace_by_id(
            PROJECT_UUID, 'trace-duration'
        )

        # Duration should be the max of all spans
        assert result.duration_ms == 350.0
        assert result.trace_status == TraceStatus.SUCCESS

    async def test_get_trace_by_id_warning_child_error(self):
        """Test WARNING: root span OK but child span has error."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        request_uuid = '12345678-1234-5678-1234-567812345678'
        self.otel_traces_dao.get_spans_by_trace_id = AsyncMock(
            return_value=[
                SpanRecord(
                    timestamp=base_time,
                    trace_id='trace-warn',
                    request_uuid=request_uuid,
                    span_id='span-root',
                    span_name='request',
                    service_name='ai-gateway',
                    duration=200_000_000,
                    status_code='Unset',
                    parent_span_id='',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                ),
                SpanRecord(
                    timestamp=base_time + dt.timedelta(milliseconds=10),
                    trace_id='trace-warn',
                    request_uuid=request_uuid,
                    span_id='span-child',
                    span_name='llm_call',
                    service_name='ai-gateway',
                    duration=100_000_000,
                    status_code='ERROR',
                    parent_span_id='span-root',
                    route_name='test-route',
                    api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                    api_key_name='test-key',
                    group_uuid='550e8400-e29b-41d4-a716-446655440003',
                    group_name='test-group',
                ),
            ]
        )

        result = await self.tracing_service.get_trace_by_id(PROJECT_UUID, 'trace-warn')

        assert result.error_count == 1
        assert result.trace_status == TraceStatus.WARNING

    # --- get_traces (list) tests ---

    async def test_get_traces_bounds_the_span_lookups_to_the_page_dates(self):
        # Two traces whose root spans are three days apart.
        first = dt.datetime(2025, 1, 5, 23, 0, tzinfo=dt.timezone.utc)
        last = dt.datetime(2025, 1, 8, 10, 0, tzinfo=dt.timezone.utc)
        rows = []
        for trace_id, created_at in [('trace-old', first), ('trace-new', last)]:
            row = MagicMock()
            row.trace_id = trace_id
            row.request_uuid = None
            row.route_name = 'my-route'
            row.group_name = None
            row.group_uuid = None
            row.api_key_name = None
            row.api_key_uuid = None
            row.duration_ms = 10.0
            row.tags = []
            row.request_type = None
            row.created_at = created_at
            rows.append(row)
        mock_page = MagicMock(spec=Page)
        mock_page.items = rows
        mock_page.total = 2
        self.otel_traces_dao.get_root_traces_paginated = AsyncMock(
            return_value=mock_page
        )
        self.otel_traces_dao.get_spans_stats_by_trace_ids = AsyncMock(return_value={})
        self.otel_traces_dao.get_root_span_error_by_trace_ids = AsyncMock(
            return_value=set()
        )

        await self.tracing_service.get_traces(
            project_uuid=PROJECT_UUID,
            route_names=None,
            group_uuids=None,
            key_uuids=None,
            _from=None,
            _to=None,
            params=Params(page=1, size=50),
        )

        # One day of margin each side, for a trace that crossed midnight.
        window = (dt.date(2025, 1, 4), dt.date(2025, 1, 9))
        trace_ids = ['trace-old', 'trace-new']
        self.otel_traces_dao.get_spans_stats_by_trace_ids.assert_called_once_with(
            trace_ids, *window
        )
        self.otel_traces_dao.get_root_span_error_by_trace_ids.assert_called_once_with(
            trace_ids, *window
        )

    async def test_get_traces(self):
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        trace_id = 'trace-123'
        request_uuid = '12345678-1234-5678-1234-567812345678'

        # Create a mock row object that has attributes
        mock_row = MagicMock()
        mock_row.trace_id = trace_id
        mock_row.request_uuid = request_uuid
        mock_row.route_name = 'my-route'
        mock_row.group_name = 'my-group'
        mock_row.group_uuid = '550e8400-e29b-41d4-a716-446655440004'
        mock_row.api_key_name = 'my-key'
        mock_row.api_key_uuid = '660e8400-e29b-41d4-a716-446655440004'
        mock_row.duration_ms = 1500.0
        mock_row.created_at = base_time

        mock_page = MagicMock(spec=Page)
        mock_page.items = [mock_row]
        mock_page.total = 1

        self.otel_traces_dao.get_root_traces_paginated = AsyncMock(
            return_value=mock_page
        )
        self.otel_traces_dao.get_spans_stats_by_trace_ids = AsyncMock(
            return_value={
                trace_id: SpanStats(
                    span_count=3,
                    error_count=1,
                    input_tokens=200,
                    output_tokens=300,
                    last_span=base_time + dt.timedelta(seconds=1),
                )
            }
        )
        self.otel_traces_dao.get_root_span_error_by_trace_ids = AsyncMock(
            return_value=set()  # Root span has no error
        )

        res = await self.tracing_service.get_traces(
            project_uuid=PROJECT_UUID,
            route_names=['my-route'],
            group_uuids=None,
            key_uuids=None,
            _from=base_time,
            _to=base_time + dt.timedelta(hours=1),
            params=Params(page=1, size=50),
        )

        assert isinstance(res, Page)
        assert res.total == 1
        assert res.page == 1
        assert res.size == 50
        assert len(res.items) == 1

        item = res.items[0]
        assert item.trace_id == trace_id
        assert item.request_uuid == UUID(request_uuid)
        assert item.route_name == 'my-route'
        assert item.group_name == 'my-group'
        assert item.group_uuid == UUID('550e8400-e29b-41d4-a716-446655440004')
        assert item.api_key_name == 'my-key'
        assert item.api_key_uuid == UUID('660e8400-e29b-41d4-a716-446655440004')
        assert item.duration_ms == 1500.0
        assert item.total_spans == 3
        assert item.error_count == 1
        assert item.trace_status == TraceStatus.WARNING  # Child errors, root OK
        assert item.input_tokens == 200
        assert item.output_tokens == 300
        assert item.total_tokens == 500
        assert item.created_at == int(base_time.timestamp())
        assert item.latest_span_ts == int(
            (base_time + dt.timedelta(seconds=1)).timestamp()
        )

    async def test_get_traces_includes_tags(self):
        """TraceDTO.tags comes straight from the paginated row, no extra DAO call."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        trace_id = 'trace-tags'

        mock_row = MagicMock()
        mock_row.trace_id = trace_id
        mock_row.request_uuid = ''
        mock_row.route_name = 'my-route'
        mock_row.group_name = None
        mock_row.group_uuid = ''
        mock_row.api_key_name = None
        mock_row.api_key_uuid = ''
        mock_row.duration_ms = 1500.0
        mock_row.created_at = base_time
        mock_row.tags = ['env=prod']

        mock_page = MagicMock(spec=Page)
        mock_page.items = [mock_row]
        mock_page.total = 1

        self.otel_traces_dao.get_root_traces_paginated = AsyncMock(
            return_value=mock_page
        )
        self.otel_traces_dao.get_spans_stats_by_trace_ids = AsyncMock(return_value={})
        self.otel_traces_dao.get_root_span_error_by_trace_ids = AsyncMock(
            return_value=set()
        )

        res = await self.tracing_service.get_traces(
            project_uuid=PROJECT_UUID,
            route_names=None,
            group_uuids=None,
            key_uuids=None,
            _from=base_time,
            _to=base_time + dt.timedelta(hours=1),
            params=Params(page=1, size=50),
            tags=['env=prod'],
        )

        assert res.items[0].tags == ['env=prod']
        call_args = self.otel_traces_dao.get_root_traces_paginated.call_args
        assert call_args.kwargs['tags'] == ['env=prod']

    async def test_get_traces_includes_request_type(self):
        """TraceDTO.request_type comes from the row; unknown or empty is None."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)

        def make_row(trace_id: str, request_type: str) -> MagicMock:
            row = MagicMock()
            row.trace_id = trace_id
            row.request_uuid = ''
            row.route_name = 'my-route'
            row.group_uuid = ''
            row.api_key_uuid = ''
            row.duration_ms = 10.0
            row.created_at = base_time
            row.tags = []
            row.request_type = request_type
            return row

        mock_page = MagicMock(spec=Page)
        mock_page.items = [
            make_row('t-embed', 'embeddings'),
            make_row('t-unknown', ''),
        ]
        mock_page.total = 2

        self.otel_traces_dao.get_root_traces_paginated = AsyncMock(
            return_value=mock_page
        )
        self.otel_traces_dao.get_spans_stats_by_trace_ids = AsyncMock(return_value={})
        self.otel_traces_dao.get_root_span_error_by_trace_ids = AsyncMock(
            return_value=set()
        )

        res = await self.tracing_service.get_traces(
            project_uuid=PROJECT_UUID,
            route_names=None,
            group_uuids=None,
            key_uuids=None,
            _from=None,
            _to=None,
            params=Params(page=1, size=50),
            request_types=[RequestType.EMBEDDINGS],
        )

        by_trace_id = {item.trace_id: item.request_type for item in res.items}
        assert by_trace_id == {'t-embed': RequestType.EMBEDDINGS, 't-unknown': None}
        call_args = self.otel_traces_dao.get_root_traces_paginated.call_args
        assert call_args.kwargs['request_types'] == [RequestType.EMBEDDINGS]

    async def test_get_traces_no_span_data(self):
        """Test that get_traces uses defaults when no span stats available."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        trace_id = 'trace-456'

        # Create a mock row object that has attributes
        mock_row = MagicMock()
        mock_row.trace_id = trace_id
        mock_row.request_uuid = ''
        mock_row.route_name = 'my-route'
        mock_row.group_name = ''
        mock_row.group_uuid = ''
        mock_row.api_key_name = 'my-key'
        mock_row.api_key_uuid = ''
        mock_row.duration_ms = 500.0
        mock_row.created_at = base_time

        mock_page = MagicMock(spec=Page)
        mock_page.items = [mock_row]
        mock_page.total = 1

        self.otel_traces_dao.get_root_traces_paginated = AsyncMock(
            return_value=mock_page
        )
        self.otel_traces_dao.get_spans_stats_by_trace_ids = AsyncMock(return_value={})
        self.otel_traces_dao.get_root_span_error_by_trace_ids = AsyncMock(
            return_value=set()
        )

        res = await self.tracing_service.get_traces(
            project_uuid=PROJECT_UUID,
            route_names=None,
            group_uuids=None,
            key_uuids=None,
            _from=None,
            _to=None,
            params=Params(page=1, size=50),
        )

        item = res.items[0]
        assert item.total_spans == 0
        assert item.error_count == 0
        assert item.trace_status == TraceStatus.SUCCESS  # No errors
        assert item.total_tokens == 0
        assert item.request_uuid is None
        # When no span data, use created_at as fallback for latest_span_ts
        assert item.latest_span_ts == int(base_time.timestamp())

    async def test_get_traces_trace_status(self):
        """SUCCESS: no errors; WARNING: root OK + child errors; ERROR: root error."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        trace_id = 'trace-1'
        mock_row = MagicMock()
        mock_row.trace_id = trace_id
        mock_row.request_uuid = '11111111-1111-1111-1111-111111111111'
        mock_row.route_name = 'my-route'
        mock_row.group_name = ''
        mock_row.group_uuid = ''
        mock_row.api_key_name = ''
        mock_row.api_key_uuid = ''
        mock_row.duration_ms = 100.0
        mock_row.created_at = base_time
        mock_page = MagicMock(spec=Page)
        mock_page.items = [mock_row]
        mock_page.total = 1
        self.otel_traces_dao.get_root_traces_paginated = AsyncMock(
            return_value=mock_page
        )

        for span_count, error_count, root_errors, expected in (
            (1, 0, set(), TraceStatus.SUCCESS),
            (3, 1, set(), TraceStatus.WARNING),
            (2, 1, {trace_id}, TraceStatus.ERROR),
        ):
            with self.subTest(expected=expected):
                self.otel_traces_dao.get_spans_stats_by_trace_ids = AsyncMock(
                    return_value={
                        trace_id: SpanStats(
                            span_count=span_count,
                            error_count=error_count,
                            input_tokens=0,
                            output_tokens=0,
                            last_span=base_time,
                        )
                    }
                )
                self.otel_traces_dao.get_root_span_error_by_trace_ids = AsyncMock(
                    return_value=root_errors
                )

                res = await self.tracing_service.get_traces(
                    project_uuid=PROJECT_UUID,
                    route_names=None,
                    group_uuids=None,
                    key_uuids=None,
                    _from=None,
                    _to=None,
                    params=Params(page=1, size=50),
                )

                item = res.items[0]
                assert item.error_count == error_count
                assert item.trace_status == expected

    async def test_get_traces_with_combined_filters(self):
        """Test that all filters are passed correctly to DAO when combined."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)

        mock_page = MagicMock(spec=Page)
        mock_page.items = []
        mock_page.total = 0

        self.otel_traces_dao.get_root_traces_paginated = AsyncMock(
            return_value=mock_page
        )

        await self.tracing_service.get_traces(
            project_uuid=PROJECT_UUID,
            route_names=['route-a', 'route-b'],
            group_uuids=[UUID('550e8400-e29b-41d4-a716-446655440001')],
            key_uuids=[
                UUID('660e8400-e29b-41d4-a716-446655440001'),
                UUID('660e8400-e29b-41d4-a716-446655440002'),
            ],
            _from=base_time,
            _to=base_time + dt.timedelta(hours=1),
            params=Params(page=2, size=25),
        )

        call_args = self.otel_traces_dao.get_root_traces_paginated.call_args
        assert call_args.args[1] == ['route-a', 'route-b']  # route_names
        assert call_args.args[2] == [
            UUID('550e8400-e29b-41d4-a716-446655440001')
        ]  # group_uuids
        assert call_args.args[3] == [
            UUID('660e8400-e29b-41d4-a716-446655440001'),
            UUID('660e8400-e29b-41d4-a716-446655440002'),
        ]  # key_uuids
        assert call_args.args[6] == Params(page=2, size=25)  # params

    # --- get_span_by_id tests ---

    async def test_get_span_by_id_not_found(self):
        """Test that GatewayNotFoundError is raised when span not found."""
        self.otel_traces_dao.get_span_by_trace_and_span_id = AsyncMock(
            return_value=None
        )

        with pytest.raises(GatewayNotFoundError) as exc_info:
            await self.tracing_service.get_span_by_id(
                PROJECT_UUID, 'trace-123', 'span-456'
            )

        assert "Span 'span-456' not found in trace 'trace-123'" in str(exc_info.value)

    async def test_get_span_by_id_success(self):
        """Test retrieving a span with all fields."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_span_by_trace_and_span_id = AsyncMock(
            return_value=SpanRecord(
                timestamp=base_time,
                trace_id='trace-123',
                request_uuid='12345678-1234-5678-1234-567812345678',
                span_id='span-456',
                span_name='invoke',
                service_name='ai-gateway',
                duration=100_000_000,  # 100ms in nanoseconds
                status_code='Unset',
                parent_span_id='parent-span',
                route_name='test-route',
                api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                api_key_name='test-key-clickhouse',  # stale name
                group_uuid='550e8400-e29b-41d4-a716-446655440003',
                group_name='test-group-clickhouse',  # stale name
                output_tokens='100',
                input_tokens='200',
                span_attributes={'custom.attr': 'value'},
                status_message=None,
                events=[],
            )
        )

        self.key_service.get_names_by_uuids.return_value = {
            UUID('660e8400-e29b-41d4-a716-446655440003'): 'test-key'
        }
        self.group_service.get_names_by_uuids.return_value = {
            UUID('550e8400-e29b-41d4-a716-446655440003'): 'test-group'
        }

        result = await self.tracing_service.get_span_by_id(
            PROJECT_UUID, 'trace-123', 'span-456'
        )

        assert isinstance(result, SpanDTO)
        assert result.trace_id == 'trace-123'
        assert result.span_id == 'span-456'
        assert result.span_name == 'invoke'
        assert result.request_uuid == UUID('12345678-1234-5678-1234-567812345678')
        assert result.duration_ms == 100.0  # 100ms
        assert result.created_at == int(base_time.timestamp())
        assert result.output_tokens == 100
        assert result.input_tokens == 200
        assert result.total_tokens == 300
        assert result.route_name == 'test-route'
        assert result.api_key_uuid == UUID('660e8400-e29b-41d4-a716-446655440003')
        assert result.api_key_name == 'test-key'
        assert result.group_uuid == UUID('550e8400-e29b-41d4-a716-446655440003')
        assert result.group_name == 'test-group'
        assert result.attributes == {'custom.attr': 'value'}
        assert result.status_message is None
        assert result.error_count == 0
        assert result.error_events == []

    async def test_get_span_by_id_with_error_events(self):
        """Test that error events are converted from events list."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_span_by_trace_and_span_id = AsyncMock(
            return_value=SpanRecord(
                timestamp=base_time,
                trace_id='trace-123',
                request_uuid='12345678-1234-5678-1234-567812345678',
                span_id='span-456',
                span_name='invoke',
                service_name='ai-gateway',
                duration=100_000_000,
                status_code='Error',
                parent_span_id='',
                route_name='test-route',
                api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                api_key_name='test-key',
                group_uuid='550e8400-e29b-41d4-a716-446655440003',
                group_name='test-group',
                output_tokens='50',
                input_tokens='100',
                span_attributes={},
                status_message='Something went wrong',
                events=[
                    {
                        'name': 'exception',
                        'timestamp': '2025-01-08T10:00:00Z',
                        'attributes': {'error.type': 'TimeoutError'},
                    },
                    {
                        'name': 'exception',
                        'timestamp': '2025-01-08T10:00:02Z',
                        'attributes': {'error.type': 'ValueError'},
                    },
                ],
            )
        )

        result = await self.tracing_service.get_span_by_id(
            PROJECT_UUID, 'trace-123', 'span-456'
        )

        assert len(result.error_events) == 2
        assert result.error_count == 2
        # Check first exception event
        assert result.error_events[0].name == 'exception'
        assert result.error_events[0].attributes == {'error.type': 'TimeoutError'}
        # Check second exception event
        assert result.error_events[1].name == 'exception'
        assert result.error_events[1].attributes == {'error.type': 'ValueError'}
        # Check status_message is passed through
        assert result.status_message == 'Something went wrong'

    async def test_a_span_failed_without_exception_events_counts_one_error(self):
        """A refusal sets the span status only: it is still one error."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_span_by_trace_and_span_id = AsyncMock(
            return_value=SpanRecord(
                timestamp=base_time,
                trace_id='trace-123',
                request_uuid='12345678-1234-5678-1234-567812345678',
                span_id='span-456',
                span_name='a2a_request.workflow',
                service_name='ai-gateway',
                duration=100_000_000,
                status_code='Error',
                parent_span_id='',
                route_name='test-route',
                api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                api_key_name='test-key',
                group_uuid='550e8400-e29b-41d4-a716-446655440003',
                group_name='test-group',
                output_tokens='',
                input_tokens='',
                span_attributes={},
                status_message='A2A hop limit exceeded (max_hops=3)',
                events=[],
            )
        )

        result = await self.tracing_service.get_span_by_id(
            PROJECT_UUID, 'trace-123', 'span-456'
        )

        assert result.error_events == []
        assert result.error_count == 1

    async def test_get_span_by_id_without_events(self):
        """Test that empty error_events list is returned when no events."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_span_by_trace_and_span_id = AsyncMock(
            return_value=SpanRecord(
                timestamp=base_time,
                trace_id='trace-123',
                request_uuid='12345678-1234-5678-1234-567812345678',
                span_id='span-456',
                span_name='invoke',
                service_name='ai-gateway',
                duration=100_000_000,
                status_code='Unset',
                parent_span_id='',
                route_name='test-route',
                api_key_uuid='660e8400-e29b-41d4-a716-446655440003',
                api_key_name='test-key',
                group_uuid='550e8400-e29b-41d4-a716-446655440003',
                group_name='test-group',
                output_tokens='',
                input_tokens='',
                span_attributes={},
                status_message=None,
                events=[],
            )
        )

        result = await self.tracing_service.get_span_by_id(
            PROJECT_UUID, 'trace-123', 'span-456'
        )

        assert result.error_events == []
        assert result.error_count == 0
        # Empty strings for tokens should be parsed as 0
        assert result.output_tokens == 0
        assert result.input_tokens == 0
        assert result.total_tokens == 0

    async def test_get_span_by_id_with_empty_uuids(self):
        """Test that empty UUIDs are handled correctly and converted to None."""
        base_time = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
        self.otel_traces_dao.get_span_by_trace_and_span_id = AsyncMock(
            return_value=SpanRecord(
                timestamp=base_time,
                trace_id='trace-123',
                request_uuid='',
                span_id='span-456',
                span_name='invoke',
                service_name='ai-gateway',
                duration=100_000_000,
                status_code='Unset',
                parent_span_id='',
                route_name='',
                api_key_uuid='',
                api_key_name='',
                group_uuid='',
                group_name='',
                output_tokens='10',
                input_tokens='20',
                span_attributes={'key': 'value'},
                status_message=None,
                events=[],
            )
        )

        result = await self.tracing_service.get_span_by_id(
            PROJECT_UUID, 'trace-123', 'span-456'
        )

        assert result.request_uuid is None
        assert result.api_key_uuid is None
        assert result.group_uuid is None
        assert result.route_name is None
        assert result.api_key_name is None
        assert result.group_name is None
        assert result.error_count == 0
