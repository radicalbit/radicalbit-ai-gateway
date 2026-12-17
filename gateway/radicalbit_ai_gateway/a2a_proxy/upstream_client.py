from collections.abc import (
    AsyncGenerator,
    AsyncIterable,
    Awaitable,
    Callable,
    Mapping,
    Sequence,
)
import json
import logging
from typing import Any

import httpx

from radicalbit_ai_gateway.a2a_proxy.errors import (
    JSON_RPC_UPSTREAM_ERROR,
    A2aUpstreamError,
)
from radicalbit_ai_gateway.a2a_proxy.headers import (
    build_upstream_headers,
    response_headers,
)
from radicalbit_ai_gateway.a2a_proxy.jsonrpc import request_id_of
from radicalbit_ai_gateway.a2a_proxy.sse import SseDataParser
from radicalbit_ai_gateway.models.a2a_agent import A2aAgent
from radicalbit_ai_gateway.telemetry.tracing import record_error, task
from radicalbit_ai_gateway.utils import jsonrpc
from radicalbit_ai_gateway.utils.app_config import get_app_config
from radicalbit_ai_gateway.utils.trace_attributes import set_a2a_attributes

logger = logging.getLogger(get_app_config().log_config.logger_name)

CONNECT_TIMEOUT_SECONDS = 5.0
CARD_TIMEOUT_SECONDS = 5.0

# Observes a JSON-RPC payload an agent answered.
OnPayload = Callable[[Any], Awaitable[None]]


class A2aUpstreamAnswer:
    """An agent's answer, read whole. The call's span records its JSON-RPC
    payload, None if it is not JSON, as its output (``to_json``).
    """

    def __init__(
        self,
        status_code: int,
        content: bytes,
        media_type: str,
        headers: dict[str, str],
        payload: Any,
    ) -> None:
        self.status_code = status_code
        self.content = content
        self.media_type = media_type
        self.headers = headers
        self.payload = payload

    def to_json(self) -> object:
        return self.payload


class A2aUpstreamStream:
    """An agent's SSE answer, relayed as it arrives: its chunks
    (``body_iterator``), and what runs once the relay is done (``when_sent``).

    The call's span ends with it, as with a streaming response (see
    ``tracing``): whoever sends it calls ``sent`` once it is done, however it
    ends. The span then records the JSON-RPC payloads of the events relayed,
    in order, as its output (``to_json``).
    """

    def __init__(
        self,
        body_iterator: AsyncIterable[bytes],
        status_code: int,
        headers: dict[str, str],
        payloads: list[Any],
    ) -> None:
        self.body_iterator = body_iterator
        self.status_code = status_code
        self.headers = headers
        self.payloads = payloads
        self._when_sent: tuple[Callable[[], Awaitable[None]], ...] = ()

    def to_json(self) -> object:
        return self.payloads

    def when_sent(self, callback: Callable[[], Awaitable[None]]) -> None:
        self._when_sent = (*self._when_sent, callback)

    async def sent(self) -> None:
        for callback in self._when_sent:
            await callback()


def _is_sse(response: httpx.Response) -> bool:
    content_type = str(response.headers.get('content-type', ''))
    return content_type.startswith('text/event-stream')


class A2aUpstreamClient:
    """Stateless outbound A2A client: one HTTP request per operation.

    A JSON-RPC answer is relayed as-is. An SSE answer is relayed chunk by
    chunk as it arrives; a side parser reads its ``data:`` payloads only to
    observe them.
    """

    def __init__(
        self, http_client_factory: Callable[[], httpx.AsyncClient] | None = None
    ) -> None:
        self._http_client_factory = http_client_factory or httpx.AsyncClient

    @task(name='a2a_upstream_card')
    async def get_card(self, agent: A2aAgent) -> dict[str, Any]:
        """Return the agent's card, as the agent serves it."""
        url = agent.url.rstrip('/') + agent.card_path
        try:
            async with self._http_client_factory() as client:
                response = await client.get(
                    url, headers=agent.headers, timeout=CARD_TIMEOUT_SECONDS
                )
                response.raise_for_status()
                card = response.json()
        except (httpx.HTTPError, ValueError) as e:
            logger.warning('Agent card of %s unavailable: %r', agent.agent_id, e)
            raise A2aUpstreamError(
                agent.agent_id, f"Upstream agent '{agent.agent_id}' unreachable"
            ) from e
        if not isinstance(card, dict):
            raise A2aUpstreamError(
                agent.agent_id,
                f"Upstream agent '{agent.agent_id}' sent an invalid card",
            )
        return card

    @task(name='a2a_upstream_request')
    async def send(
        self,
        agent: A2aAgent,
        message: Any,
        *,
        content: bytes,
        client_headers: Mapping[str, str],
        client_query: Sequence[tuple[str, str]],
        hops: int,
        on_payload: OnPayload,
    ) -> A2aUpstreamAnswer | A2aUpstreamStream:
        """Send ``message``, the JSON-RPC request ``content`` holds, to
        ``agent``; return its answer read whole, or the stream relaying it.
        ``client_query``, the query parameters the client sent, is added to
        the agent's url: A2A lets a client name its version there.

        ``on_payload`` observes each JSON-RPC payload the agent answers: the
        answer, or each SSE event, as it arrives, then the error event that
        ends a broken stream. An event it fails on is logged: the stream goes
        on.

        Raises ``A2aUpstreamError`` if the agent cannot be reached, or its
        answer breaks before it is read.
        """
        client = self._http_client_factory()
        request = client.build_request(
            'POST',
            # Merged: httpx's params would replace the agent url's own query.
            httpx.URL(agent.url).copy_merge_params(list(client_query)),
            content=content,
            headers=build_upstream_headers(agent, client_headers, hops),
            timeout=httpx.Timeout(agent.timeout, connect=CONNECT_TIMEOUT_SECONDS),
        )
        try:
            response = await client.send(request, stream=True)
        except httpx.HTTPError as e:
            await client.aclose()
            raise self._unreachable(agent, e) from e
        set_a2a_attributes(upstream_status=response.status_code)
        if _is_sse(response):
            return self._relay(agent, client, response, message, on_payload)
        try:
            raw = await response.aread()
        except httpx.HTTPError as e:
            raise self._unreachable(agent, e) from e
        finally:
            await response.aclose()
            await client.aclose()
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None  # not JSON-RPC: relayed untouched
        await on_payload(payload)
        return A2aUpstreamAnswer(
            status_code=response.status_code,
            content=raw,
            media_type=response.headers.get('content-type', 'application/json'),
            headers=response_headers(response.headers),
            payload=payload,
        )

    @staticmethod
    def _unreachable(agent: A2aAgent, error: httpx.HTTPError) -> A2aUpstreamError:
        # The agent id only: the agent's url can carry credentials.
        logger.warning('A2A agent %s unreachable: %r', agent.agent_id, error)
        return A2aUpstreamError(
            agent.agent_id, f"Upstream agent '{agent.agent_id}' unreachable"
        )

    @staticmethod
    def _relay(
        agent: A2aAgent,
        client: httpx.AsyncClient,
        response: httpx.Response,
        message: Any,
        on_payload: OnPayload,
    ) -> A2aUpstreamStream:
        """Relay an SSE response chunk by chunk, as it arrives. A stream that
        breaks ends with a JSON-RPC error event.
        """

        payloads: list[Any] = []

        async def observe(data: str) -> None:
            try:
                payload = json.loads(data)
                payloads.append(payload)
                await on_payload(payload)
            except Exception:
                # A bad event or a store failure must not cut the stream.
                logger.exception(
                    'Failed to record an SSE event from %s', agent.agent_id
                )

        async def chunks() -> AsyncGenerator[bytes]:
            parser = SseDataParser()
            try:
                async for chunk in response.aiter_bytes():
                    yield chunk  # relayed first: observing must not add latency
                    for data in parser.feed(chunk):
                        await observe(data)
            except httpx.HTTPError as e:
                logger.warning('A2A agent %s stream broke: %r', agent.agent_id, e)
                record_error(e)
                error = jsonrpc.error_message(
                    request_id_of(message),
                    JSON_RPC_UPSTREAM_ERROR,
                    f"Upstream agent '{agent.agent_id}' stream interrupted",
                )
                data = json.dumps(error)
                await observe(data)
                yield f'event: error\ndata: {data}\n\n'.encode()
            finally:
                await response.aclose()
                await client.aclose()

        body = chunks()
        stream = A2aUpstreamStream(
            body, response.status_code, response_headers(response.headers), payloads
        )
        # A client that leaves mid-stream leaves the body suspended: closing
        # it closes the upstream.
        stream.when_sent(body.aclose)
        return stream
