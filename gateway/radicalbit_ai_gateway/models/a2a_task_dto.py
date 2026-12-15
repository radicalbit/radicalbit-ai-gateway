from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class A2aSkillDTO(BaseModel):
    id: str
    name: str
    description: str
    tags: list[str]

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aAgentCardDTO(BaseModel):
    """The parts of an upstream agent card the console shows."""

    name: str
    description: str
    version: str
    streaming: bool
    push_notifications: bool
    skills: list[A2aSkillDTO]

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aAgentDTO(BaseModel):
    """An agent of a route. ``url`` is its upstream URL, from the config.

    ``card`` is null when the agent's card can't be read.
    """

    alias: str
    url: str
    reachable: bool
    card: A2aAgentCardDTO | None

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aRouteAgentsDTO(BaseModel):
    route_name: str
    agents: list[A2aAgentDTO]

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aTaskDTO(BaseModel):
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

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aTaskEventDTO(BaseModel):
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

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aRefusedCallDTO(BaseModel):
    """One A2A invocation the gateway refused before any task existed.

    ``agent_alias`` is the agent the caller named. Key and group names are
    the ones the event recorded. ``timestamp`` is epoch seconds.
    """

    timestamp: int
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

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aTaskLlmCallDTO(BaseModel):
    """One LLM request tagged with the task: when it started (epoch seconds),
    the model that answered, its tokens and cost.
    """

    timestamp: int
    request_uuid: UUID
    model: str
    input_tokens: int
    output_tokens: int
    cost: float

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aTaskLlmUsageDTO(BaseModel):
    """The LLM requests tagged ``a2a_task_id=<task id>``: their totals, and
    the first of them (``items``, oldest first, at most ``LLM_CALLS_LIMIT``).
    """

    calls: int
    input_tokens: int
    output_tokens: int
    cost: float
    items: list[A2aTaskLlmCallDTO] = []

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aTaskStateDTO(BaseModel):
    """One state of a task's journey: when the gateway saw the task enter it,
    and for how long it stayed, null while it is the current state.

    ``request_uuid`` is the call during which the gateway saw it: for a
    WORKING that ends a wait, the caller's answer.

    ``observed_after_ms`` is set on a first state the gateway saw in the
    response of a non-streaming call (a SendMessage): the time from the
    call's arrival at the gateway to the moment it saw that state. The
    task's states in between were not visible to the gateway.
    """

    state: str
    entered_at: datetime
    duration_ms: int | None
    request_uuid: UUID | None = None
    observed_after_ms: int | None = None

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aTaskJourneyDTO(BaseModel):
    """The states a task went through, as the gateway observed them, oldest
    first.

    ``input_wait_ms`` is the time spent waiting for the caller
    (INPUT_REQUIRED and AUTH_REQUIRED), up to now if the task still waits:
    ``input_wait_ongoing`` then.
    """

    states: list[A2aTaskStateDTO]
    input_wait_ms: int
    input_wait_ongoing: bool

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aTaskDetailDTO(BaseModel):
    task: A2aTaskDTO
    events: list[A2aTaskEventDTO]
    journey: A2aTaskJourneyDTO
    llm: A2aTaskLlmUsageDTO

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )
