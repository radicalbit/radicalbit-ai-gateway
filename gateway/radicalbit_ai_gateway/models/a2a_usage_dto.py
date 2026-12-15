from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class A2aKeyUsageDTO(BaseModel):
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

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aAgentChartDataSeriesDTO(BaseModel):
    """One line on the A2A invocations chart.

    ``uuid`` is null when the series is an agent alias or a JSON-RPC method,
    whose name is the identifier.
    """

    name: str
    uuid: UUID | None = None
    data: list[int]

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )


class A2aAgentChartDataDTO(BaseModel):
    """A2A invocations over time, one series per entity in the grouping.

    Every series is zero-filled across ``timestamp``.
    """

    granularity: Literal['hours', 'days', 'weeks', 'months']
    timestamp: list[int]
    data: list[A2aAgentChartDataSeriesDTO]
    total: int

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, protected_namespaces=()
    )
