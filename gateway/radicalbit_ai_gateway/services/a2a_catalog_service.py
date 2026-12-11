import asyncio
from collections.abc import Callable
import copy
import logging
import time
from typing import Any

import httpx

from radicalbit_ai_gateway.models.a2a_agent import A2aAgent
from radicalbit_ai_gateway.utils.app_config import get_app_config

logger = logging.getLogger(get_app_config().log_config.logger_name)

# Where the gateway serves an agent's card, relative to the agent's URL
CARD_PATH = '/.well-known/agent-card.json'
CARD_TIMEOUT_SECONDS = 5.0
GATEWAY_SCHEME = 'gateway'


class A2aAgentUnreachableError(Exception):
    """The card of an upstream agent could not be fetched."""


def _rewrite_card(card: dict[str, Any], rpc_url: str) -> dict[str, Any]:
    """Point the card at the gateway and replace its security with the
    gateway's bearer key.

    Only JSON-RPC interfaces are kept: that is the only binding the gateway
    proxies.
    """
    out = copy.deepcopy(card)
    out['supportedInterfaces'] = [
        {**iface, 'url': rpc_url}
        for iface in out.get('supportedInterfaces', [])
        if iface.get('protocolBinding', 'JSONRPC') == 'JSONRPC'
    ]
    out['securitySchemes'] = {
        GATEWAY_SCHEME: {
            'httpAuthSecurityScheme': {
                'scheme': 'Bearer',
                'description': 'Radicalbit AI Gateway API key',
            }
        }
    }
    out['securityRequirements'] = [{'schemes': {GATEWAY_SCHEME: {}}}]
    out.pop('signatures', None)  # the rewrite invalidates upstream signatures
    for skill in out.get('skills', []):
        skill.pop('securityRequirements', None)  # they name upstream schemes
    return out


def _matches(card: dict[str, Any], tag: str | None, skill: str | None) -> bool:
    skills = card.get('skills', [])
    if tag and not any(tag in s.get('tags', []) for s in skills):
        return False
    if skill:
        needle = skill.lower()
        fields = ('id', 'name', 'description')
        if not any(needle in str(s.get(f, '')).lower() for s in skills for f in fields):
            return False
    return True


class A2aCatalogService:
    """The cards of a route's A2A agents, as the gateway exposes them.

    Upstream cards are fetched lazily and kept for ``ttl_seconds``; each
    response rewrites them for the caller's base URL.
    """

    def __init__(
        self,
        http_client_factory: Callable[[], httpx.AsyncClient] | None = None,
        ttl_seconds: float = 60,
    ) -> None:
        self._http_client_factory = http_client_factory or httpx.AsyncClient
        self._ttl_seconds = ttl_seconds
        # (project, alias, upstream card URL) -> (expires at, upstream card)
        self._cards: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}

    def agent_rpc_url(
        self, base_url: str, project_name: str, route_name: str, alias: str
    ) -> str:
        return f'{base_url.rstrip("/")}/{project_name}/{route_name}/a2a/agents/{alias}'

    async def card(
        self, base_url: str, project_name: str, route_name: str, agent: A2aAgent
    ) -> dict[str, Any]:
        """Return the agent's card, rewritten to point at the gateway.

        Raises A2aAgentUnreachableError when the upstream card can't be read.
        """
        upstream = await self._upstream_card(project_name, agent)
        rpc_url = self.agent_rpc_url(base_url, project_name, route_name, agent.alias)
        return _rewrite_card(upstream, rpc_url)

    async def catalog(
        self,
        base_url: str,
        project_name: str,
        route_name: str,
        agents: list[A2aAgent],
        tag: str | None,
        skill: str | None,
        name: str | None,
    ) -> dict[str, Any]:
        """List the cards of ``agents`` that match the filters: ``name`` the
        exact alias, ``tag`` exactly one of a skill's tags, ``skill`` a
        case-insensitive substring of a skill's id, name or description.

        Agents whose card can't be read are listed as unreachable.
        """
        selected = [a for a in agents if name is None or a.alias == name]
        cards = await asyncio.gather(
            *(self.card(base_url, project_name, route_name, a) for a in selected),
            return_exceptions=True,
        )
        found: list[dict[str, Any]] = []
        unreachable: list[str] = []
        for agent, card in zip(selected, cards, strict=True):
            if isinstance(card, A2aAgentUnreachableError):
                unreachable.append(agent.alias)
            elif isinstance(card, BaseException):
                raise card
            elif _matches(card, tag, skill):
                rpc_url = self.agent_rpc_url(
                    base_url, project_name, route_name, agent.alias
                )
                found.append(
                    {'name': agent.alias, 'card_url': rpc_url + CARD_PATH, 'card': card}
                )
        return {'agents': found, 'unreachable': unreachable}

    async def _upstream_card(
        self, project_name: str, agent: A2aAgent
    ) -> dict[str, Any]:
        url = agent.url.rstrip('/') + agent.card_path
        key = (project_name, agent.alias, url)
        cached = self._cards.get(key)
        if cached is not None and cached[0] > time.monotonic():
            return cached[1]
        try:
            async with self._http_client_factory() as client:
                response = await client.get(
                    url, headers=agent.headers, timeout=CARD_TIMEOUT_SECONDS
                )
                response.raise_for_status()
                card = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning('Agent card of %s unavailable: %r', agent.alias, exc)
            raise A2aAgentUnreachableError(
                f"Upstream agent '{agent.alias}' unreachable"
            ) from exc
        if not isinstance(card, dict):
            raise A2aAgentUnreachableError(
                f"Upstream agent '{agent.alias}' sent an invalid card"
            )
        self._cards[key] = (time.monotonic() + self._ttl_seconds, card)
        return card
