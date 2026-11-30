"""Bound a ClickHouse query to a time window, so it reads only the days it needs.

``event``, ``request_event`` and ``alert`` are partitioned by ``DATE``, a column
``MATERIALIZED toDate(TIMESTAMP)``. ClickHouse prunes partitions only on
conditions over the partition key itself: a bound on ``TIMESTAMP`` alone reads
every partition. So next to each ``TIMESTAMP`` bound this adds the matching
``DATE`` bound. It never changes which rows match: ``TIMESTAMP`` still does
that, ``DATE`` only lets ClickHouse skip the days that cannot match.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement
from sqlalchemy.sql.base import ReadOnlyColumnCollection


def _utc_date(moment: datetime, slack: int) -> date:
    """Return the UTC day of ``moment``, as ``toDate(TIMESTAMP)`` gives it.

    ``TIMESTAMP`` is ``DateTime64(9, 'UTC')``, so ``DATE`` is its UTC day. A
    naive datetime has no known zone: widen the bound by ``slack`` days so it
    holds whatever zone it was meant in.
    """
    if moment.tzinfo is None:
        return moment.date() + timedelta(days=slack)
    return moment.astimezone(UTC).date()


def add_time_window(
    conditions: list[ColumnElement[Any]],
    table_columns: ReadOnlyColumnCollection[str, Any],
    _from: datetime | None,
    _to: datetime | None,
    *,
    to_inclusive: bool = True,
) -> None:
    """Append ``_from <= TIMESTAMP <= _to`` and the ``DATE`` bounds that match.

    With ``to_inclusive=False`` the end is exclusive: ``TIMESTAMP < _to``.
    """
    if _from is not None:
        conditions.append(table_columns['TIMESTAMP'] >= _from)
        conditions.append(table_columns['DATE'] >= _utc_date(_from, -1))
    if _to is not None:
        end = table_columns['TIMESTAMP']
        conditions.append(end <= _to if to_inclusive else end < _to)
        conditions.append(table_columns['DATE'] <= _utc_date(_to, 1))
