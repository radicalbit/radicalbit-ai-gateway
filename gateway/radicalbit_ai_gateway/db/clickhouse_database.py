import logging

from sqlalchemy import MetaData
from sqlalchemy.engine.url import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.ext.declarative import DeferredReflection
from sqlalchemy.orm import declarative_base

from radicalbit_ai_gateway.utils.app_config import ClickHouseConfig, get_app_config

logger = logging.getLogger(get_app_config().log_config.logger_name)

# Connections SQLAlchemy keeps open to ClickHouse, and how many more it may
# open under load. With the async dialect each connection is its own HTTP
# client holding one connection, so these bound the HTTP connections too.
POOL_SIZE = 5
MAX_OVERFLOW = 10


class Reflected(DeferredReflection):
    __abstract__ = True


ClickHouseBaseTable = declarative_base(metadata=MetaData(schema='default'))


class ClickHouseDatabase:
    def __init__(self, conf: ClickHouseConfig):
        self._db_url = URL.create(
            drivername='clickhousedb+async',
            username=conf.clickhouse_db_user,
            password=conf.clickhouse_db_pwd,
            host=conf.clickhouse_db_host,
            port=conf.clickhouse_db_http_port,
            database=conf.clickhouse_db_name,
        )
        self._engine: AsyncEngine | None = None
        self._SessionFactory: async_sessionmaker[AsyncSession] | None = None
        self._connected = False

    def connect(self):
        """Build the engine. It opens no connection yet."""
        logger.info('Trying to connect to Clickhouse DB')
        if not self._connected:
            logger.info('Connecting to the Clickhouse DB')
            # tz_mode='schema': a column declared with a timezone reads back
            # tz-aware, instead of the driver's default naive UTC.
            self._engine = create_async_engine(
                self._db_url,
                pool_pre_ping=True,
                pool_size=POOL_SIZE,
                max_overflow=MAX_OVERFLOW,
                connect_args={'tz_mode': 'schema'},
            )
            self._SessionFactory = async_sessionmaker(
                bind=self._engine, expire_on_commit=False
            )
            self._connected = True
        else:
            logger.warning('Not connecting. Connection with the DB already established')

    async def dispose(self):
        """Close the pooled connections."""
        if self._engine is not None:
            await self._engine.dispose()

    def reset_connection(self):
        logger.info('Resetting DB connection')
        self._engine = None
        self._SessionFactory = None
        self._connected = False

    async def init_mappings(self):
        logger.info('Initiating DB orm mappings')
        if self._engine is None:
            raise RuntimeError('Not connected to the DB: call connect() first')
        async with self._engine.connect() as conn:
            await conn.run_sync(Reflected.prepare)

    def begin_session(self) -> AsyncSession:
        """Open a session, to use with ``async with``."""
        if self._SessionFactory is None:
            raise RuntimeError('Not connected to the DB: call connect() first')
        return self._SessionFactory()

    @property
    def db_url(self):
        return self._db_url
