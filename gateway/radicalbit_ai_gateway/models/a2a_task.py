from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class A2aTaskUpdate:
    """What one agent response or SSE event says about a task."""

    task_id: str
    context_id: str | None
    state: str | None


@dataclass(frozen=True)
class A2aTaskOwner:
    """The caller a task belongs to: whoever the gateway first saw it for."""

    key_uuid: UUID
    group_uuid: UUID
