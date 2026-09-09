"""BUILD_SPEC §3.1."""

from __future__ import annotations

from datetime import date, timedelta

from app.services.trend import (
    MIN_READINGS_IN_WINDOW,
    trend_at,
    trend_series,
    weights_by_date,
)

MONDAY = date(2026, 9, 14)


def test_weights_by_date_drops_nulls():
    rows = [(MONDAY, 90.0), (MONDAY + timedelta(days=1), None)]
    assert weights_by_date(rows) == {MONDAY: 90.0}


def test_trend_is_a_trailing_seven_day_mean():
    weights = {MONDAY + timedelta(days=i): 90.0 + i for i in range(7)}
    day = MONDAY + timedelta(days=6)
    assert trend_at(day, weights) == sum(90.0 + i for i in range(7)) / 7


def test_window_is_inclusive_of_both_ends_and_excludes_day_seven_back():
    weights = {MONDAY + timedelta(days=i): 90.0 for i in range(8)}
    weights[MONDAY] = 200.0  # 7 days before the target day
    day = MONDAY + timedelta(days=7)
    assert trend_at(day, weights) == 90.0


def test_trend_is_undefined_below_the_minimum_reading_count():
    weights = {MONDAY: 90.0, MONDAY + timedelta(days=1): 90.5}
    assert len(weights) < MIN_READINGS_IN_WINDOW
    assert trend_at(MONDAY + timedelta(days=1), weights) is None


def test_series_breaks_rather_than_interpolating_across_a_gap():
    """A fortnight of silence must leave holes, not a straight line drawn over
    the missing days."""
    weights = {MONDAY + timedelta(days=i): 90.0 for i in range(5)}
    resumed = MONDAY + timedelta(days=20)
    weights.update({resumed + timedelta(days=i): 88.0 for i in range(3)})

    series = trend_series(weights, MONDAY, resumed + timedelta(days=2))
    by_date = {p.date: p.trend for p in series}

    assert by_date[MONDAY + timedelta(days=4)] is not None
    assert by_date[MONDAY + timedelta(days=12)] is None
    assert by_date[resumed + timedelta(days=2)] == 88.0


def test_series_covers_every_calendar_day_including_unlogged_ones():
    weights = {MONDAY: 90.0, MONDAY + timedelta(days=3): 89.0}
    series = trend_series(weights, MONDAY, MONDAY + timedelta(days=5))
    assert len(series) == 6
    assert [p.raw for p in series] == [90.0, None, None, 89.0, None, None]


def test_series_is_empty_when_the_range_is_inverted():
    assert trend_series({}, MONDAY + timedelta(days=1), MONDAY) == []
