"""A time window bounds TIMESTAMP, and DATE so ClickHouse prunes partitions."""

from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from sqlalchemy import ColumnElement

from radicalbit_ai_gateway.db.dao.time_window import add_time_window
from radicalbit_ai_gateway.db.tables.event_table import Event

C = Event.__table__.c


def _bounds(conditions: list[ColumnElement[bool]]) -> list[tuple[str, str, object]]:
    """Read each condition back as (column, operator, value)."""
    out: list[tuple[str, str, object]] = []
    for condition in conditions:
        compiled = condition.compile()
        [value] = compiled.params.values()
        column, operator = str(compiled).split()[:2]
        out.append((column.rsplit('.', 1)[-1].strip('"'), operator, value))
    return out


def _window(_from, _to, **kwargs):
    conditions: list[ColumnElement[bool]] = []
    add_time_window(conditions, C, _from, _to, **kwargs)
    return _bounds(conditions)


def test_no_window_adds_nothing():
    assert _window(None, None) == []


def test_an_aware_window_bounds_date_on_its_utc_days():
    # 01:30 at +05:30 is still the 3rd in UTC; 23:00 at -05:00 is the 5th.
    _from = datetime(2026, 3, 4, 1, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    _to = datetime(2026, 3, 4, 23, 0, tzinfo=timezone(timedelta(hours=-5)))

    assert _window(_from, _to) == [
        ('TIMESTAMP', '>=', _from),
        ('DATE', '>=', date(2026, 3, 3)),
        ('TIMESTAMP', '<=', _to),
        ('DATE', '<=', date(2026, 3, 5)),
    ]


def test_a_naive_window_gets_a_day_of_slack_each_side():
    _from, _to = datetime(2026, 3, 4, 12), datetime(2026, 3, 5)

    assert _window(_from, _to) == [
        ('TIMESTAMP', '>=', _from),
        ('DATE', '>=', date(2026, 3, 3)),
        ('TIMESTAMP', '<=', _to),
        ('DATE', '<=', date(2026, 3, 6)),
    ]


@pytest.mark.parametrize(('to_inclusive', 'operator'), [(True, '<='), (False, '<')])
def test_the_end_of_the_window_is_inclusive_unless_asked(to_inclusive, operator):
    _to = datetime(2026, 3, 5, tzinfo=UTC)

    assert _window(None, _to, to_inclusive=to_inclusive) == [
        ('TIMESTAMP', operator, _to),
        ('DATE', '<=', date(2026, 3, 5)),
    ]
