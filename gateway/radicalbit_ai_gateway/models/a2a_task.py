from dataclasses import dataclass
from uuid import UUID

WORKING_STATE = 'TASK_STATE_WORKING'
# The states in which a task waits for its caller.
INPUT_WAIT_STATES = frozenset({'TASK_STATE_INPUT_REQUIRED', 'TASK_STATE_AUTH_REQUIRED'})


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
