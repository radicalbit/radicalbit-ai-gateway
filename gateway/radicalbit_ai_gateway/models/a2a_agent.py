from typing import Any, Generic

from pydantic import BaseModel, ConfigDict, Field, field_validator

from radicalbit_ai_gateway.models.credentials import SecretValue

# Hop limit of a route that does not set a2a_max_hops.
DEFAULT_A2A_MAX_HOPS = 3


class A2aAgent(BaseModel, Generic[SecretValue]):
    model_config = ConfigDict(extra='forbid')

    agent_id: str = Field(
        ...,
        description=(
            'Unique id of the A2A agent configuration; the agent is exposed on a '
            "route at '/{project}/{route}/a2a/agents/{agent_id}'."
        ),
        examples=['indexer', 'pdf-generator'],
    )
    url: str = Field(
        ...,
        description='Upstream JSON-RPC endpoint of the A2A agent.',
        examples=['http://indexer:9101'],
    )
    card_path: str = Field(
        default='/.well-known/agent-card.json',
        description="Path of the agent card, relative to 'url'.",
    )
    timeout: float = Field(
        default=300.0,
        gt=0,
        description='Timeout in seconds of a request to the agent.',
    )
    headers: dict[str, SecretValue] = Field(
        default_factory=dict,
        description=(
            'Static headers sent to the upstream agent. Sensitive values must '
            'use !secret references.'
        ),
    )

    @field_validator('agent_id')
    @classmethod
    def validate_agent_id(cls, v: str) -> str:
        agent_id = v.strip()
        if not agent_id:
            raise ValueError('A2A agent_id must not be empty.')
        if any(c.isspace() for c in agent_id):
            raise ValueError(f"A2A agent_id '{agent_id}' must not contain whitespace.")
        if '/' in agent_id:
            raise ValueError(
                f"A2A agent_id '{agent_id}' must not contain '/' "
                '(it is a segment of the agent URL).'
            )
        return agent_id

    def to_json(self) -> dict[str, Any]:
        """Return what tracing records for the agent: everything but its url
        and headers, which can carry credentials.
        """
        return self.model_dump(exclude={'url', 'headers'})
