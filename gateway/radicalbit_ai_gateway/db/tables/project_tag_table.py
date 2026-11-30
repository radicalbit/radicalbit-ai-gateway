"""The tags each project's requests carry, one row per distinct ``key=value``.

Created by migration 008 with the materialized view ``project_tag_mv``, which
adds the tags of every row inserted into ``request_event``. It is an
AggregatingMergeTree: a tag seen again may stay a duplicate row until parts
merge, so read it with DISTINCT. Only the columns the DAOs read are declared.
"""

from clickhouse_connect.cc_sqlalchemy.types import UUID
from sqlalchemy import Column, MetaData, String, Table

project_tag = Table(
    'project_tag',
    MetaData(schema='default'),
    Column('PROJECT_UUID', UUID),
    Column('TAG_KEY', String),
    Column('TAG_VALUE', String),
)
