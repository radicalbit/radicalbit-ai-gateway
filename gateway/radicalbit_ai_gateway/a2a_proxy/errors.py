from radicalbit_ai_gateway.utils.jsonrpc import INTERNAL_ERROR

# Not MCP's -32000: A2A clients have always read an agent the gateway cannot
# reach, or whose stream breaks, as InternalError, the code the A2A SDK
# answers a failure inside an agent with.
JSON_RPC_UPSTREAM_ERROR = INTERNAL_ERROR


class A2aUpstreamError(Exception):
    """Failure while calling an upstream A2A agent: for its card, or for a
    JSON-RPC request.

    ``message`` must stay sanitized (agent id only — never url or headers); full
    detail is logged at the raise site. Deliberately not an ``AppError``: on
    the JSON-RPC endpoint an upstream failure is a JSON-RPC error body over
    HTTP 200, not an HTTP error response.
    """

    def __init__(
        self, agent_id: str, message: str, code: int = JSON_RPC_UPSTREAM_ERROR
    ):
        super().__init__(message)
        self.agent_id = agent_id
        self.message = message
        self.code = code
