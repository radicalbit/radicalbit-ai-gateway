"""A2A invocation fields land in their own columns, not in the attributes map."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

from radicalbit_ai_gateway.events.events_processor import emit_event
from radicalbit_ai_gateway.models.event_payload import (
    A2aInvocationEventPayload,
    A2aTaskStatusChangeEventPayload,
    McpInvocationEventPayload,
)
from radicalbit_ai_gateway.models.event_type import EventType

BUFFER = 'radicalbit_ai_gateway.events.events_processor._events_buffer'

A2A_FIELDS = {
    'a2a_method',
    'a2a_agent',
    'a2a_task_id',
    'a2a_context_id',
    'a2a_state',
    'a2a_hops',
    'a2a_denied',
}

ENVELOPE = {
    'request_uuid': '11111111-1111-1111-1111-111111111111',
    'route_name': 'agents',
    'api_key_uuid': '22222222-2222-2222-2222-222222222222',
    'api_key_name': 'key',
    'group_uuid': '33333333-3333-3333-3333-333333333333',
    'group_name': 'group',
}


def _payload(**overrides) -> A2aInvocationEventPayload:
    fields = {
        **ENVELOPE,
        'value': 1.0,
        'event_type': EventType.A2A_INVOCATION,
        'a2a_method': 'SendMessage',
        'a2a_agent': 'indexer',
        'a2a_task_id': 'task-1',
        'a2a_context_id': 'ctx-1',
        'a2a_state': 'TASK_STATE_WORKING',
        'a2a_hops': 2,
    }
    return A2aInvocationEventPayload.model_validate({**fields, **overrides})


def _emit_and_capture(
    payload: A2aInvocationEventPayload
    | A2aTaskStatusChangeEventPayload
    | McpInvocationEventPayload,
) -> dict[str, Any]:
    with patch(BUFFER) as buffer:
        emit_event(payload)
    return buffer.add.call_args.args[0]


def test_the_invocation_fields_have_their_own_columns():
    row = _emit_and_capture(_payload())

    assert row['EVENT_TYPE'] is EventType.A2A_INVOCATION
    assert row['A2A_METHOD'] == 'SendMessage'
    assert row['A2A_AGENT'] == 'indexer'
    assert row['A2A_TASK_ID'] == 'task-1'
    assert row['A2A_CONTEXT_ID'] == 'ctx-1'
    assert row['A2A_STATE'] == 'TASK_STATE_WORKING'
    assert row['A2A_HOPS'] == 2
    assert row['A2A_DENIED'] == ''


def test_a_refusal_records_its_reason():
    row = _emit_and_capture(_payload(a2a_state='', a2a_denied='hop_limit'))

    assert row['A2A_DENIED'] == 'hop_limit'
    assert row['A2A_TASK_ID'] == 'task-1'


def test_a2a_fields_do_not_leak_into_the_attributes_map():
    row = _emit_and_capture(_payload())

    assert not A2A_FIELDS & set(row['ATTRIBUTES'])


def test_only_the_method_is_required():
    row = _emit_and_capture(
        A2aInvocationEventPayload(
            **ENVELOPE,
            event_type=EventType.A2A_INVOCATION,
            value=1.0,
            a2a_method='ListTasks',
        )
    )

    assert row['A2A_METHOD'] == 'ListTasks'
    assert (row['A2A_AGENT'], row['A2A_TASK_ID'], row['A2A_STATE']) == ('', '', '')
    assert row['A2A_HOPS'] == 0


def test_other_events_write_the_empty_defaults():
    row = _emit_and_capture(
        McpInvocationEventPayload(
            **ENVELOPE,
            event_type=EventType.MCP_INVOCATION,
            value=1.0,
            mcp_method='tools/call',
        )
    )

    assert row['A2A_METHOD'] == ''
    assert row['A2A_HOPS'] == 0
    assert row['A2A_DENIED'] == ''


def test_a_task_status_is_recorded_at_the_time_it_was_observed():
    observed_at = datetime(2025, 1, 8, 10, 0, 0, tzinfo=UTC)
    row = _emit_and_capture(
        A2aTaskStatusChangeEventPayload(
            **ENVELOPE,
            event_type=EventType.A2A_TASK_STATUS_CHANGE,
            value=1.0,
            a2a_method='SendStreamingMessage',
            a2a_agent='indexer',
            a2a_task_id='task-1',
            a2a_state='TASK_STATE_INPUT_REQUIRED',
            observed_at=observed_at,
        )
    )

    assert row['EVENT_TYPE'] is EventType.A2A_TASK_STATUS_CHANGE
    assert row['TIMESTAMP'] == observed_at
    assert (row['A2A_TASK_ID'], row['A2A_STATE']) == (
        'task-1',
        'TASK_STATE_INPUT_REQUIRED',
    )
    assert row['A2A_METHOD'] == 'SendStreamingMessage'
    assert 'observed_at' not in row['ATTRIBUTES']
