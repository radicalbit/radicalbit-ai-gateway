"""JSON-RPC 2.0 framing helpers for the inbound JSON-RPC endpoints, MCP's and
A2A's.

Protocol-level failures are carried as JSON-RPC ``error`` objects. Which of
them travel over HTTP 200 is each endpoint's rule: MCP answers an envelope it
cannot attribute to a well-formed request (parse / invalid request) over HTTP
400, A2A answers every failure over HTTP 200.
"""

from typing import Any, TypeGuard

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

RequestId = str | int


def is_valid_request_id(request_id: Any) -> TypeGuard[RequestId]:
    """Check the JSON-RPC request ``id``: string or integer, never null."""
    return isinstance(request_id, RequestId) and not isinstance(request_id, bool)


def result_message(request_id: RequestId, result: dict[str, Any]) -> dict[str, Any]:
    return {'jsonrpc': '2.0', 'id': request_id, 'result': result}


def error_message(
    request_id: RequestId | None,
    code: int,
    message: str,
    data: Any = None,
) -> dict[str, Any]:
    error: dict[str, Any] = {'code': code, 'message': message}
    if data is not None:
        error['data'] = data
    return {'jsonrpc': '2.0', 'id': request_id, 'error': error}
