import asyncio
import time
from typing import Any

from radicalbit_ai_gateway.a2a_proxy.card import CARD_PATH, agent_rpc_url, rewrite_card
from radicalbit_ai_gateway.a2a_proxy.errors import A2aUpstreamError
from radicalbit_ai_gateway.a2a_proxy.upstream_client import A2aUpstreamClient
from radicalbit_ai_gateway.models.a2a_agent import A2aAgent
from radicalbit_ai_gateway.models.a2a_proxy_dto import A2aCatalogAgentDTO, A2aCatalogDTO

DEFAULT_CARD_TTL_SECONDS = 60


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

    Upstream cards are fetched lazily and kept for ``ttl_seconds``, in this
    process: the card endpoint and the console read them on every route,
    whatever its ``caching:``. Each response rewrites them for the caller's
    base URL.
    """

    def __init__(
        self,
        upstream_client: A2aUpstreamClient,
        ttl_seconds: float = DEFAULT_CARD_TTL_SECONDS,
    ) -> None:
        self._upstream_client = upstream_client
        self._ttl_seconds = ttl_seconds
        # (project, agent_id, upstream card URL) -> (expires at, upstream card)
        self._cards: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}

    async def card(
        self, base_url: str, project_name: str, route_name: str, agent: A2aAgent
    ) -> dict[str, Any]:
        """Return the agent's card, rewritten to point at the gateway.

        Raises ``A2aUpstreamError`` when the upstream card can't be read.
        """
        upstream = await self._upstream_card(project_name, agent)
        rpc_url = agent_rpc_url(base_url, project_name, route_name, agent.agent_id)
        return rewrite_card(upstream, rpc_url)

    async def catalog(
        self,
        base_url: str,
        project_name: str,
        route_name: str,
        agents: list[A2aAgent],
        tag: str | None,
        skill: str | None,
        name: str | None,
    ) -> A2aCatalogDTO:
        """List the cards of ``agents`` that match the filters: ``name`` the
        exact agent id, ``tag`` exactly one of a skill's tags, ``skill`` a
        case-insensitive substring of a skill's id, name or description.

        Agents whose card can't be read are listed as unreachable.
        """
        selected = [a for a in agents if name is None or a.agent_id == name]
        cards = await asyncio.gather(
            *(self.card(base_url, project_name, route_name, a) for a in selected),
            return_exceptions=True,
        )
        found: list[A2aCatalogAgentDTO] = []
        unreachable: list[str] = []
        for agent, card in zip(selected, cards, strict=True):
            if isinstance(card, A2aUpstreamError):
                unreachable.append(agent.agent_id)
            elif isinstance(card, BaseException):
                raise card
            elif _matches(card, tag, skill):
                rpc_url = agent_rpc_url(
                    base_url, project_name, route_name, agent.agent_id
                )
                found.append(
                    A2aCatalogAgentDTO(
                        name=agent.agent_id, card_url=rpc_url + CARD_PATH, card=card
                    )
                )
        return A2aCatalogDTO(agents=found, unreachable=unreachable)

    async def _upstream_card(
        self, project_name: str, agent: A2aAgent
    ) -> dict[str, Any]:
        key = (project_name, agent.agent_id, agent.url.rstrip('/') + agent.card_path)
        cached = self._cards.get(key)
        if cached is not None and cached[0] > time.monotonic():
            return cached[1]
        card = await self._upstream_client.get_card(agent)
        self._cards[key] = (time.monotonic() + self._ttl_seconds, card)
        return card
