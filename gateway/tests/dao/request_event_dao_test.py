import datetime as dt

import pytest
from typing_extensions import override

from tests.common import db_mock
from tests.common.db_integration_ch import DatabaseIntegrationClickhouse

from radicalbit_ai_gateway.db.dao.request_event_dao import RequestEventDAO
from radicalbit_ai_gateway.db.models.event import RequestStats
from radicalbit_ai_gateway.models.request_event_type import RequestStatus, RequestType

T0 = dt.datetime(2025, 1, 8, 10, 0, 0, tzinfo=dt.timezone.utc)
H = dt.timedelta(hours=1)
M = dt.timedelta(minutes=1)
D = dt.timedelta(days=1)
PROJECT = db_mock.TEST_PROJECT_UUID
S = RequestStatus.SUCCESS
HE = RequestStatus.HANDLED_ERROR
UE = RequestStatus.UNHANDLED_ERROR


def _event(route, at, status=S, **kwargs):
    return db_mock.get_sample_request_event(
        timestamp=at,
        route_name=route,
        request_status=status,
        http_status_code=200 if status == S else 500,
        project_uuid=PROJECT,
        **kwargs,
    )


def _midnight(at):
    return at.replace(hour=0, minute=0, second=0, microsecond=0)


class RequestEventDAOTest(DatabaseIntegrationClickhouse):
    @override
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.request_event_dao = RequestEventDAO(cls.db)

    async def test_chart_data_buckets_filter_route_status_and_time(self):
        dao = self.request_event_dao
        window = (T0, T0 + 2 * H)
        empty_window = (T0 - D, T0 - D + 2 * H)
        two_days = (T0, T0 + 2 * D)
        self.insert(
            [
                _event('rb-gateway', T0),
                _event('rb-gateway', T0 + 30 * M, HE),
                _event('rb-gateway', T0 + H),
                _event('rb-gateway', T0 + H + 30 * M),
                _event('rb-gateway', T0 + 12 * H),
                _event('rb-gateway', T0 + D),
                _event('rb-gateway', T0 + D + 12 * H, UE),
                _event('other-route', T0, HE),
                _event('other-route', T0 + 30 * M, UE),
                _event('other-route', T0 + H, HE),
                _event('other-route', T0 + H),
            ]
        )

        async def chart(_from, _to, granularity, tz=0, route='rb-gateway'):
            res = await dao.get_request_chart_data(
                PROJECT, route, _from, _to, granularity, tz
            )
            return [(p.bucket, p.total_requests) for p in res]

        async def grouped(_from, _to, granularity):
            res = await dao.get_request_chart_data_grouped(
                PROJECT, 'rb-gateway', _from, _to, granularity, 0
            )
            return [(p.bucket, p.success_count, p.error_count) for p in res]

        async def errors(route, _from, _to, granularity='hours'):
            res = await dao.get_request_error_chart_data(
                PROJECT, route, granularity, _from, _to, 0
            )
            return [(p.bucket, p.total_requests) for p in res]

        # Hourly buckets count rb-gateway only; other-route is filtered out.
        assert await chart(*window, 'hours') == [(T0, 2), (T0 + H, 2)]
        # A whole-hour offset keeps hour buckets on the same instants.
        hourly_gmt1 = await dao.get_request_chart_data(
            PROJECT, 'rb-gateway', *window, 'hours', 3600
        )
        assert [(p.bucket, p.total_requests, p.timestamp) for p in hourly_gmt1] == [
            (T0, 2, int(T0.timestamp())),
            (T0 + H, 2, int((T0 + H).timestamp())),
        ]
        assert await chart(*two_days, 'days') == [
            (_midnight(T0), 5),
            (_midnight(T0 + D), 2),
        ]
        # GMT+3: 22:00 UTC falls into the next local day, buckets start 21:00 UTC.
        local_midnight = _midnight(T0) - 3 * H
        assert await chart(*two_days, 'days', tz=3 * 3600) == [
            (local_midnight, 4),
            (local_midnight + D, 2),
            (local_midnight + 2 * D, 1),
        ]
        assert await grouped(*window, 'hours') == [(T0, 1, 1), (T0 + H, 2, 0)]
        # The error chart drops successes and other routes.
        assert await errors('other-route', *window) == [(T0, 2), (T0 + H, 1)]
        assert await errors('rb-gateway', *two_days, 'days') == [
            (_midnight(T0), 1),
            (_midnight(T0 + D), 1),
        ]
        assert await errors(None, None, None) == []
        assert await chart(*empty_window, 'hours') == []
        assert await grouped(*empty_window, 'hours') == []
        assert await errors('rb-gateway', *empty_window) == []

    async def test_request_stats_global_and_most_requested_route(self):
        dao = self.request_event_dao
        window = (T0, T0 + H)
        routes = ['route-a', 'route-b']
        assert await dao.get_request_stats_global(PROJECT, *window) == RequestStats()
        assert await dao.get_most_requested_route(PROJECT, routes, *window) is None

        self.insert(
            [
                _event('route-a', T0),
                _event('route-b', T0 + 10 * M),
                _event('route-a', T0 + 20 * M, UE),
                # MCP returns JSON-RPC failures as an `error` body over HTTP 200:
                # REQUEST_STATUS, not HTTP_STATUS_CODE, classifies it as an error.
                db_mock.get_sample_request_event(
                    project_uuid=PROJECT,
                    timestamp=T0 + 30 * M,
                    route_name='route-a',
                    request_type=RequestType.MCP,
                    request_status=HE,
                    http_status_code=200,
                    error_type='mcp_jsonrpc_error',
                    error_code='-32602',
                ),
                # So does A2A: a refused or failed call.
                db_mock.get_sample_request_event(
                    project_uuid=PROJECT,
                    timestamp=T0 + 40 * M,
                    route_name='route-a',
                    request_type=RequestType.A2A,
                    request_status=HE,
                    http_status_code=200,
                    error_type='a2a_jsonrpc_error',
                    error_code='-32001',
                ),
                # Outside the window.
                _event('route-b', T0 + 3 * H),
                _event('route-b', T0 + 10 * D),
            ]
        )

        stats = dao.get_request_stats_global
        assert await stats(PROJECT, *window) == RequestStats(
            successful_requests=2,
            error_requests=3,
            total_requests=5,
            last_request_timestamp=T0 + 40 * M,
        )
        assert await stats(PROJECT, None, None) == RequestStats(
            successful_requests=4,
            error_requests=3,
            total_requests=7,
            last_request_timestamp=T0 + 10 * D,
        )
        assert {
            'window': await dao.get_most_requested_route(PROJECT, routes, *window),
            'later': await dao.get_most_requested_route(
                PROJECT, routes, T0 + 2 * H, T0 + 11 * D
            ),
            'no_routes': await dao.get_most_requested_route(PROJECT, [], None, None),
        } == {'window': 'route-a', 'later': 'route-b', 'no_routes': None}

    async def test_get_most_route_with_error(self):
        # Each day is a separate scenario, queried over its own one-hour window.
        days = [T0 + n * D for n in range(6)]
        self.insert(
            [
                # day 1: successes only.
                _event('route-a', days[1]),
                # day 2: route-a 2 errors out of 5 requests.
                _event('route-a', days[2], HE),
                _event('route-a', days[2], UE),
                *[_event('route-a', days[2]) for _ in range(3)],
                # day 3: route-a 1/4, route-b 2/3, route-c (not configured) 1/1.
                _event('route-a', days[3], HE),
                *[_event('route-a', days[3]) for _ in range(3)],
                _event('route-b', days[3], HE),
                _event('route-b', days[3], UE),
                _event('route-b', days[3]),
                _event('route-c', days[3], HE),
                # day 4: route-a 2/2, route-b 1/2; route-a successes outside the
                # window would drop it to 2/5 if they were counted.
                _event('route-a', days[4], HE),
                _event('route-a', days[4], UE),
                _event('route-b', days[4], HE),
                _event('route-b', days[4]),
                *[_event('route-a', days[4] + 3 * H) for _ in range(3)],
                # day 5: a single failed request is enough: route-b 1/4.
                *[_event('route-a', days[5]) for _ in range(2)],
                _event('route-b', days[5], HE),
                *[_event('route-b', days[5]) for _ in range(3)],
            ]
        )

        async def worst(day):
            res = await self.request_event_dao.get_most_route_with_error(
                PROJECT, ['route-a', 'route-b'], day, day + H
            )
            return res and (res.route_name, res.error_perc)

        assert [await worst(day) for day in days] == [
            None,
            None,
            ('route-a', pytest.approx(40.0)),
            ('route-b', pytest.approx(200 / 3)),
            ('route-a', 100.0),
            ('route-b', 25.0),
        ]
        assert (
            await self.request_event_dao.get_most_route_with_error(
                PROJECT, [], None, None
            )
            is None
        )

    async def test_error_breakdown_counts_errors_by_type(self):
        def err(route, at, status, error_type):
            return _event(route, at, status, error_type=error_type)

        self.insert(
            [
                _event('route-A', T0),
                err('route-A', T0 + M, HE, 'RateLimit'),
                err('route-A', T0 + 2 * M, HE, 'RateLimit'),
                err('route-A', T0 + 3 * M, UE, 'Timeout'),
                err('route-B', T0 + 4 * M, HE, 'Timeout'),
                err('route-B', T0 + 5 * M, UE, 'Auth'),
                err('route-A', T0 + D, HE, 'RateLimit'),
            ]
        )

        async def breakdown(route, _from=T0, _to=T0 + H):
            res = await self.request_event_dao.get_error_breakdown(
                PROJECT, route, _from, _to
            )
            return [(e.error_type, e.count) for e in res]

        # Most frequent first; equal counts by error type.
        assert await breakdown(None) == [('RateLimit', 2), ('Timeout', 2), ('Auth', 1)]
        assert await breakdown('route-A') == [('RateLimit', 2), ('Timeout', 1)]
        assert await breakdown('route-A', None, None) == [
            ('RateLimit', 3),
            ('Timeout', 1),
        ]
        assert await breakdown('route-C') == []
