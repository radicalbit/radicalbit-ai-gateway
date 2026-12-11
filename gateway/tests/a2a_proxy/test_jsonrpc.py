import pytest

from radicalbit_ai_gateway.a2a_proxy import jsonrpc
from radicalbit_ai_gateway.models.a2a_task import A2aTaskUpdate


@pytest.mark.parametrize(
    ('body', 'expected'),
    [
        ({'id': 'abc'}, 'abc'),
        ({'id': 7}, 7),
        ({'id': True}, None),
        ({'id': None}, None),
        ({'id': [1]}, None),
        ([{'id': 1}], None),
    ],
)
def test_request_id_of(body, expected):
    assert jsonrpc.request_id_of(body) == expected


@pytest.mark.parametrize(
    ('method', 'params', 'expected'),
    [
        ('SendMessage', {'message': {'messageId': 'm'}}, None),
        ('SendMessage', {'message': {'taskId': 't1'}}, 't1'),
        ('SendStreamingMessage', {'message': {'taskId': 't1'}}, 't1'),
        ('SendMessage', {'message': 'not a message'}, None),
        ('GetTask', {'id': 't1'}, 't1'),
        ('CancelTask', {'id': 't1'}, 't1'),
        ('SubscribeToTask', {'id': 't1'}, 't1'),
        ('GetTaskPushNotificationConfig', {'taskId': 't1', 'id': 'cfg'}, 't1'),
        ('ListTasks', {'id': 't1'}, None),
        ('GetTask', {}, None),
    ],
)
def test_referenced_task_id(method, params, expected):
    assert jsonrpc.referenced_task_id(method, params) == expected


@pytest.mark.parametrize(
    ('result', 'expected'),
    [
        (
            {
                'task': {
                    'id': 't',
                    'contextId': 'c',
                    'status': {'state': 'TASK_STATE_WORKING'},
                }
            },
            [A2aTaskUpdate('t', 'c', 'TASK_STATE_WORKING')],
        ),
        (
            {'id': 't', 'contextId': 'c', 'status': {'state': 'TASK_STATE_CANCELED'}},
            [A2aTaskUpdate('t', 'c', 'TASK_STATE_CANCELED')],
        ),
        (
            {
                'statusUpdate': {
                    'taskId': 't',
                    'contextId': 'c',
                    'status': {'state': 'TASK_STATE_COMPLETED'},
                }
            },
            [A2aTaskUpdate('t', 'c', 'TASK_STATE_COMPLETED')],
        ),
        (
            {
                'artifactUpdate': {
                    'taskId': 't',
                    'contextId': 'c',
                    'artifact': {'artifactId': 'a'},
                }
            },
            [A2aTaskUpdate('t', 'c', None)],
        ),
        ({'message': {'messageId': 'm', 'role': 'ROLE_AGENT', 'parts': []}}, []),
        (None, []),
    ],
)
def test_task_updates(result, expected):
    assert jsonrpc.task_updates(result) == expected


def test_error_response():
    assert jsonrpc.error_response(3, jsonrpc.TASK_NOT_FOUND, 'Task not found') == {
        'jsonrpc': '2.0',
        'id': 3,
        'error': {'code': -32001, 'message': 'Task not found'},
    }
