from typing import Any

from pydantic import BaseModel, ConfigDict

from radicalbit_ai_gateway.a2a_proxy.upstream_client import A2aUpstreamStream


class A2aDispatchResult(BaseModel):
    """What the A2A JSON-RPC endpoint answers: the gateway's own JSON-RPC
    ``payload`` (a refusal), the agent's answer as it sent it (``content``),
    or the agent's ``stream``, relayed as it arrives.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    status_code: int = 200
    payload: dict[str, Any] | None = None
    content: bytes = b''
    media_type: str = 'application/json'
    headers: dict[str, str] = {}
    stream: A2aUpstreamStream | None = None
