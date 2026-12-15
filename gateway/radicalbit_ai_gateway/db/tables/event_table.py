import uuid

from clickhouse_connect.cc_sqlalchemy.engines import MergeTree
from clickhouse_connect.cc_sqlalchemy.types import (
    UUID,
    Array,
    DateTime64,
    Decimal,
    Float64,
    LowCardinality,
    Map,
    Nullable,
    String,
    UInt16,
)
from sqlalchemy import Boolean, Column, Date, func

from radicalbit_ai_gateway.db.clickhouse_database import ClickHouseBaseTable


class Event(ClickHouseBaseTable):
    __tablename__ = 'event'
    request_uuid = Column('REQUEST_UUID', UUID, primary_key=True, default=uuid.uuid4)
    timestamp = Column('TIMESTAMP', DateTime64(9, timezone='UTC'), primary_key=True)
    date = Column('DATE', Date)
    event_type = Column('EVENT_TYPE', LowCardinality(String), primary_key=True)
    route_name = Column('ROUTE_NAME', LowCardinality(String))
    project_uuid = Column('PROJECT_UUID', Nullable(UUID))
    project_name = Column('PROJECT_NAME', LowCardinality(String), default='')
    api_key_uuid = Column('API_KEY_UUID', UUID, primary_key=True, default=uuid.uuid4)
    api_key_name = Column('API_KEY_NAME', LowCardinality(String))
    group_uuid = Column('GROUP_UUID', UUID, primary_key=True, default=uuid.uuid4)
    group_name = Column('GROUP_NAME', LowCardinality(String))
    attributes = Column('ATTRIBUTES', Map(LowCardinality(String), String))
    model_id = Column('MODEL_ID', LowCardinality(String), default='')
    model_type = Column('MODEL_TYPE', LowCardinality(String), default='')
    is_cached_tokens = Column('IS_CACHED_TOKENS', Boolean, default=False)
    cache_type = Column('CACHE_TYPE', LowCardinality(String), default='')
    target = Column('TARGET', LowCardinality(String), default='')
    fallback = Column('FALLBACK', LowCardinality(String), default='')
    guardrail_name = Column('GUARDRAIL_NAME', LowCardinality(String), default='')
    guardrail_type = Column('GUARDRAIL_TYPE', LowCardinality(String), default='')
    guardrail_where = Column('GUARDRAIL_WHERE', LowCardinality(String), default='')
    guardrail_params = Column('GUARDRAIL_PARAMS', String, default='')
    guardrail_behavior = Column(
        'GUARDRAIL_BEHAVIOR', LowCardinality(String), default=''
    )
    is_judge = Column('IS_JUDGE', Boolean, default=False)
    is_routing = Column('IS_ROUTING', Boolean, default=False)
    routing_name = Column('ROUTING_NAME', LowCardinality(String), default='')
    routing_selected_model_id = Column(
        'ROUTING_SELECTED_MODEL_ID', LowCardinality(String), default=''
    )
    tags = Column('TAGS', Array(String), default=[])
    value = Column('VALUE', Float64, default=1.0)
    cost = Column('COST', Decimal(64, 9), default=0.0)
    mcp_method = Column('MCP_METHOD', LowCardinality(String), default='')
    mcp_alias = Column('MCP_ALIAS', LowCardinality(String), default='')
    mcp_target = Column('MCP_TARGET', String, default='')
    a2a_method = Column('A2A_METHOD', String, default='')
    a2a_agent = Column('A2A_AGENT', LowCardinality(String), default='')
    a2a_task_id = Column('A2A_TASK_ID', String, default='')
    a2a_context_id = Column('A2A_CONTEXT_ID', String, default='')
    a2a_state = Column('A2A_STATE', String, default='')
    a2a_hops = Column('A2A_HOPS', UInt16, default=0)
    a2a_denied = Column('A2A_DENIED', LowCardinality(String), default='')
    __table_args__ = (
        MergeTree(
            partition_by=func.toDate(
                Column('TIMESTAMP', DateTime64(9, timezone='UTC'))
            ),
            order_by=(
                'ROUTE_NAME',
                'EVENT_TYPE',
                'TIMESTAMP',
                'API_KEY_UUID',
                'GROUP_UUID',
            ),
            settings={'index_granularity': 8192},
        ),
    )
