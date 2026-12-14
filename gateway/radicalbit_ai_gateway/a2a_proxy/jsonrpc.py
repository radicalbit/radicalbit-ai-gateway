"""JSON-RPC framing and A2A 1.0 wire-shape helpers, on raw dicts.

The gateway works on raw JSON so it tolerates agents built with any A2A SDK.
Codes and shapes verified against a2a-sdk 1.4.1:

- TaskNotFoundError is -32001, InvalidRequestError -32600, InternalError
  -32603. A2A 1.0 has no "Unauthenticated" JSON-RPC code.
- SendMessage's result is ``{"task": Task}`` or ``{"message": Message}``;
  GetTask and CancelTask return a bare Task; streaming events are
  ``{"task" | "message" | "statusUpdate" | "artifactUpdate": ...}`` wrapped in a
  JSON-RPC response, one per SSE ``data:``.
- GetTask, CancelTask and SubscribeToTask name the task in ``params.id``; the
  push-config methods in ``params.taskId``; a continuation in
  ``params.message.taskId``.
"""

from typing import Any

from radicalbit_ai_gateway.models.a2a_task import A2aTaskUpdate

INVALID_REQUEST = -32600
INTERNAL_ERROR = -32603
PARSE_ERROR = -32700
# Gateway-defined, in the server error range (-32000..-32099).
HOP_LIMIT_EXCEEDED = -32099

SEND_METHODS = frozenset({'SendMessage', 'SendStreamingMessage'})
TASK_ID_METHODS = frozenset({'GetTask', 'CancelTask', 'SubscribeToTask'})
PUSH_CONFIG_METHODS = frozenset(
    {
        'CreateTaskPushNotificationConfig',
        'GetTaskPushNotificationConfig',
        'ListTaskPushNotificationConfigs',
        'DeleteTaskPushNotificationConfig',
    }
)
# The methods whose results describe the tasks the call made or named: their
# tasks are recorded. ListTasks is not one: recording its tasks would make the
# lister their creator.
TASK_RESULT_METHODS = SEND_METHODS | TASK_ID_METHODS

RequestId = str | int | None


def error_response(request_id: RequestId, code: int, message: str) -> dict[str, Any]:
    return {
        'jsonrpc': '2.0',
        'id': request_id,
        'error': {'code': code, 'message': message},
    }


def request_id_of(body: Any) -> RequestId:
    """Return the request's ``id``, None if it has no valid one."""
    if isinstance(body, dict):
        request_id = body.get('id')
        if isinstance(request_id, str | int) and not isinstance(request_id, bool):
            return request_id
    return None


def referenced_task_id(method: str, params: dict[str, Any]) -> str | None:
    """Return the existing task a request targets, which the caller must own."""
    if method in SEND_METHODS:
        message = params.get('message')
        if not isinstance(message, dict):
            return None
        task_id = message.get('taskId')
    elif method in TASK_ID_METHODS:
        task_id = params.get('id')
    elif method in PUSH_CONFIG_METHODS:
        task_id = params.get('taskId')
    else:
        return None
    return str(task_id) if task_id else None


def task_updates(result: Any) -> list[A2aTaskUpdate]:
    """Return what a SendMessage, GetTask or CancelTask result, or a streaming
    event, says about a task.
    """
    if not isinstance(result, dict):
        return []
    if isinstance(result.get('task'), dict):
        return task_updates(result['task'])
    for key in ('statusUpdate', 'artifactUpdate'):
        event = result.get(key)
        if isinstance(event, dict) and event.get('taskId'):
            status = event.get('status')
            state = status.get('state') if isinstance(status, dict) else None
            return [A2aTaskUpdate(event['taskId'], event.get('contextId'), state)]
    status = result.get('status')
    if result.get('id') and isinstance(status, dict):  # a bare Task
        return [
            A2aTaskUpdate(result['id'], result.get('contextId'), status.get('state'))
        ]
    return []
