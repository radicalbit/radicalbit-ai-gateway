import atexit
import functools
import logging
from typing import TypeVar
import unittest

from clickhouse_connect import common as clickhouse_common
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session
from testcontainers.community.clickhouse import ClickHouseContainer
from typing_extensions import override

from radicalbit_ai_gateway.db.clickhouse_database import (
    ClickHouseBaseTable,
    ClickHouseDatabase,
)
from radicalbit_ai_gateway.db.tables.alert_table import Alert
from radicalbit_ai_gateway.db.tables.event_table import Event
from radicalbit_ai_gateway.db.tables.otel_traces_table import OtelTraces
from radicalbit_ai_gateway.db.tables.request_event_table import RequestEvent
from radicalbit_ai_gateway.utils.app_config import ClickHouseConfig, get_app_config

T = TypeVar('T')

# The tests insert dicts into Map columns: bind them as ClickHouse maps, not JSON.
clickhouse_common.set_setting('dict_parameter_format', 'map')

logger = logging.getLogger(get_app_config().log_config.logger_name)


@functools.cache
def _clickhouse() -> ClickHouseContainer:
    """Start one ClickHouse for the test run: starting one takes seconds, and
    each test empties its tables when it ends.
    """
    container = ClickHouseContainer(
        'clickhouse/clickhouse-server:25.12',
        port=9000,
        username='default',
        password='default',
        dbname='default',
    )
    container.start()
    atexit.register(container.stop)
    return container


class DatabaseIntegrationClickhouse(unittest.IsolatedAsyncioTestCase):
    """ClickHouse base: tests are ``async def`` and await the DAOs.

    The DAOs read through the async engine of ``db``. Fixtures are written,
    and tables emptied, through a sync engine of their own, so class setup
    needs no event loop.
    """

    container: ClickHouseContainer | None = None
    db: ClickHouseDatabase
    sync_engine: Engine
    # Subclasses that build the schema themselves (e.g. from the ClickHouse
    # migrations) turn this off.
    create_orm_schema = True

    @override
    @classmethod
    def setUpClass(cls):
        cls.container = _clickhouse()
        cls.db_conf = ClickHouseConfig(
            clickhouse_db_host='localhost',
            clickhouse_db_http_port=cls.container.get_exposed_port(8123),
            clickhouse_db_user='default',
            clickhouse_db_pwd='default',
            clickhouse_db_name='default',
        )
        cls.db = ClickHouseDatabase(conf=cls.db_conf)
        cls.db.connect()
        cls.sync_engine = create_engine(
            cls.db.db_url.set(drivername='clickhousedb'),
            connect_args={'tz_mode': 'schema'},
        )
        if cls.create_orm_schema:
            ClickHouseBaseTable.metadata.create_all(cls.sync_engine)

    @override
    async def asyncTearDown(self) -> None:
        # Each test runs on its own event loop. A pooled async connection is
        # bound to the loop that opened it, so close them all here.
        await self.db.dispose()

    @override
    def tearDown(self) -> None:
        # Classes that seed once for all their tests override this to keep it.
        self.clean()

    @override
    @classmethod
    def tearDownClass(cls):
        cls.sync_engine.dispose()
        cls.db.reset_connection()
        cls.container = None
        del cls.db

    @classmethod
    def insert(cls, table: list[T]):
        """Insert objects into the database."""
        if not table:
            return
        with Session(cls.sync_engine) as session:
            for obj in table:
                session.add(obj)
            session.commit()

    @classmethod
    def clean(cls):
        with Session(cls.sync_engine) as session:
            session.execute(text(f'TRUNCATE TABLE {Event.__tablename__}'))
            session.execute(text(f'TRUNCATE TABLE {RequestEvent.__tablename__}'))
            session.execute(text(f'TRUNCATE TABLE {OtelTraces.__tablename__}'))
            session.execute(text(f'TRUNCATE TABLE {Alert.__tablename__}'))
            session.commit()
