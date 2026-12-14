from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class _CamelModel(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aSkillDTO(_CamelModel):
    id: str
    name: str
    description: str
    tags: list[str]


class A2aAgentCardDTO(_CamelModel):
    """The parts of an upstream agent card the console shows."""

    name: str
    description: str
    version: str
    streaming: bool
    push_notifications: bool
    skills: list[A2aSkillDTO]


class A2aAgentDTO(_CamelModel):
    """An agent of a route. ``url`` is its upstream URL, from the config.

    ``card`` is null when the agent's card can't be read.
    """

    alias: str
    url: str
    reachable: bool
    card: A2aAgentCardDTO | None


class A2aRouteAgentsDTO(_CamelModel):
    route_name: str
    agents: list[A2aAgentDTO]


class A2aTaskDTO(_CamelModel):
    """An A2A task the gateway has seen, with its owner.

    The owner's names are null once the key or group is deleted. Times are
    epoch seconds.
    """

    route_name: str
    agent_alias: str
    task_id: str
    context_id: str | None
    state: str | None
    owner_key_uuid: UUID
    owner_key_name: str | None
    owner_group_uuid: UUID
    owner_group_name: str | None
    hops: int
    created_at: int
    updated_at: int


class A2aTaskEventDTO(_CamelModel):
    """One A2A invocation that named the task, refusals included.

    Key and group names are the ones the event recorded.
    """

    timestamp: datetime
    request_uuid: UUID
    method: str
    key_uuid: UUID
    key_name: str
    group_name: str
    state: str
    hops: int
    denied: str


class A2aRefusedCallDTO(_CamelModel):
    """One A2A invocation the gateway refused before any task existed.

    ``agent_alias`` is the agent the caller named. Key and group names are
    the ones the event recorded.
    """

    timestamp: datetime
    request_uuid: UUID
    route_name: str
    agent_alias: str
    method: str
    hops: int
    denied: str
    key_uuid: UUID
    key_name: str
    group_uuid: UUID
    group_name: str


class A2aTaskLlmUsageDTO(_CamelModel):
    """The LLM requests tagged ``a2a_task_id=<task id>``."""

    calls: int
    input_tokens: int
    output_tokens: int
    cost: float


class A2aTaskStateDTO(_CamelModel):
    """One state of a task's journey: when the gateway saw the task enter it,
    and for how long it stayed, null while it is the current state.
    """

    state: str
    entered_at: datetime
    duration_ms: int | None


class A2aTaskJourneyDTO(_CamelModel):
    """The states a task went through, as the gateway observed them, oldest
    first.

    ``input_wait_ms`` is the time spent waiting for the caller
    (INPUT_REQUIRED and AUTH_REQUIRED), up to now if the task still waits:
    ``input_wait_ongoing`` then.
    """

    states: list[A2aTaskStateDTO]
    input_wait_ms: int
    input_wait_ongoing: bool


class A2aTaskDetailDTO(_CamelModel):
    task: A2aTaskDTO
    events: list[A2aTaskEventDTO]
    journey: A2aTaskJourneyDTO
    llm: A2aTaskLlmUsageDTO


class A2aKeyUsageDTO(_CamelModel):
    """One API key that made A2A invocations, as the events recorded it.

    ``denied`` counts the invocations the gateway refused. ``last_call`` is
    epoch seconds.
    """

    key_uuid: UUID
    key_name: str
    group_uuid: UUID
    group_name: str
    counter: int
    denied: int
    last_call: int
