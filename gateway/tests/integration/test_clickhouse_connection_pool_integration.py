"""The ClickHouse connection pool on real ClickHouse.

Every query SQLAlchemy may run at once gets a connection of its own, so
queries that start together run together instead of one after another.
"""

import asyncio
import gc
import time

from sqlalchemy import text

from tests.common.db_integration_ch import DatabaseIntegrationClickhouse

from radicalbit_ai_gateway.db.clickhouse_database import MAX_OVERFLOW, POOL_SIZE

AT_ONCE = POOL_SIZE + MAX_OVERFLOW
SLEEP = 0.5


class TestClickHouseConnectionPoolIntegration(DatabaseIntegrationClickhouse):
    async def test_as_many_queries_at_once_as_the_pool_allows_run_together(self):
        async def query():
            async with self.db.begin_session() as session:
                return (await session.execute(text(f'SELECT sleep({SLEEP})'))).scalar()

        # Keep the garbage collector out of the timing: late in a full test run
        # one collection over every live object can eat the whole margin.
        gc.collect()
        gc.freeze()
        try:
            started = time.monotonic()
            results = await asyncio.gather(*(query() for _ in range(AT_ONCE)))
            elapsed = time.monotonic() - started
        finally:
            gc.unfreeze()

        assert len(results) == AT_ONCE
        # One after another they would take AT_ONCE * SLEEP seconds.
        assert elapsed < 3 * SLEEP
