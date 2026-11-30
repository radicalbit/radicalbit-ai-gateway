"""A database must be connected before it maps tables or opens sessions."""

import asyncio
import logging

import pytest

from radicalbit_ai_gateway.db.clickhouse_database import ClickHouseDatabase
from radicalbit_ai_gateway.db.database import Database
from radicalbit_ai_gateway.utils.app_config import ClickHouseConfig, DBConfig

NOT_CONNECTED = r'call connect\(\) first'


def test_a_database_not_connected_neither_maps_nor_opens_sessions():
    database = Database(DBConfig())

    with pytest.raises(RuntimeError, match=NOT_CONNECTED):
        asyncio.run(database.init_mappings())
    with pytest.raises(RuntimeError, match=NOT_CONNECTED):
        database.begin_session()


def test_a_clickhouse_database_not_connected_opens_no_sessions():
    database = ClickHouseDatabase(ClickHouseConfig())

    with pytest.raises(RuntimeError, match=NOT_CONNECTED):
        database.begin_session()


def test_a_clickhouse_database_connected_twice_keeps_its_engine(caplog):
    database = ClickHouseDatabase(ClickHouseConfig())
    database.connect()
    session_factory = database._SessionFactory

    with caplog.at_level(logging.WARNING):
        database.connect()

    assert database._SessionFactory is session_factory
    assert 'Connection with the DB already established' in caplog.text
