"""The JSON the A2A proxy's own endpoints answer: a route's agent catalog and
the tasks a key created on it. Agent cards are the agents', rewritten: not
modelled here.
"""

from typing import Any

from pydantic import BaseModel


class A2aCatalogAgentDTO(BaseModel):
    """An agent of the route: its agent id, where the gateway serves its card,
    and the card.
    """

    name: str
    card_url: str
    card: dict[str, Any]


class A2aCatalogDTO(BaseModel):
    """The route's agents whose card matches the filters, and those whose
    card can't be read.
    """

    agents: list[A2aCatalogAgentDTO]
    unreachable: list[str]


class A2aRouteTaskDTO(BaseModel):
    """A task a key created on the route. Times are ISO 8601."""

    id: str
    agent: str
    context_id: str | None
    state: str | None
    hops: int
    created_at: str
    updated_at: str


class A2aRouteTasksDTO(BaseModel):
    tasks: list[A2aRouteTaskDTO]
