"""BUILD_SPEC §3.2 - §3.4 / §11 Phase 2 acceptance."""

from __future__ import annotations

from datetime import date, timedelta

from app.services.tdee import (
    CONFIDENCE_FAIR,
    CONFIDENCE_GOOD,
    CONFIDENCE_LOW,
    DailyRecord,
    bucket_daily_logs,
    headline_tdee,
    weekly_tdee,
    weekly_tdee_series,
)

from .conftest import goal_week_start, week_records


# --- §3.2 bucketing -------------------------------------------------------


def test_iso_week_53_does_not_split_across_the_year_boundary():
    """ACCEPTANCE: 2026-12-20 -> 2027-01-10 gives monotonically ordered buckets
    with no duplicate or missing week.

    2026-12-28..31 and 2027-01-01..03 are all ISO week 53 of ISO year 2026.
    Keying on `date.year` would split that single week in two and sort December
    after January.
    """
    days = [
        date(2026, 12, 20) + timedelta(days=i)
        for i in range((date(2027, 1, 10) - date(2026, 12, 20)).days + 1)
    ]
    records = [DailyRecord(date=d, weight_kg=90.0, calories=2200.0) for d in days]
    buckets = bucket_daily_logs(records)

    assert [b.key for b in buckets] == [
        (2026, 51),
        (2026, 52),
        (2026, 53),
        (2027, 1),
    ]
    assert [b.key for b in buckets] == sorted(b.key for b in buckets)
    assert len({b.key for b in buckets}) == len(buckets)

    # The week straddling the boundary is one bucket holding all seven days.
    boundary = next(b for b in buckets if b.key == (2026, 53))
    assert boundary.n_complete == 7
    assert date(2026, 12, 31).isocalendar()[0] == 2026
    assert date(2027, 1, 1).isocalendar()[0] == 2026


def test_confidence_thresholds():
    def confidence_for(complete_days: int) -> str:
        monday = date(2026, 9, 14)
        records = [
            DailyRecord(
                date=monday + timedelta(days=i),
                weight_kg=90.0,
                calories=2200.0 if i < complete_days else None,
            )
            for i in range(7)
        ]
        return bucket_daily_logs(records)[0].confidence

    assert confidence_for(7) == CONFIDENCE_GOOD
    assert confidence_for(5) == CONFIDENCE_GOOD
    assert confidence_for(4) == CONFIDENCE_FAIR
    assert confidence_for(3) == CONFIDENCE_LOW
    assert confidence_for(0) == CONFIDENCE_LOW


def test_midpoint_is_the_mean_of_contributing_weight_dates():
    """A week weighed only Fri/Sat/Sun is centred on Saturday, not Wednesday."""
    monday = date(2026, 9, 14)
    records = [
        DailyRecord(date=monday + timedelta(days=i), weight_kg=90.0, calories=2200.0)
        for i in (4, 5, 6)  # Fri, Sat, Sun
    ]
    bucket = bucket_daily_logs(records)[0]
    assert bucket.midpoint_date == monday + timedelta(days=5)  # Saturday


def test_midpoint_ignores_days_that_carry_only_calories():
    monday = date(2026, 9, 14)
    records = [
        DailyRecord(date=monday, weight_kg=90.0, calories=2200.0),
        DailyRecord(date=monday + timedelta(days=1), weight_kg=None, calories=2200.0),
        DailyRecord(date=monday + timedelta(days=2), weight_kg=90.0, calories=2200.0),
    ]
    bucket = bucket_daily_logs(records)[0]
    assert bucket.midpoint_date == monday + timedelta(days=1)
    assert bucket.days_with_weight == 2
    assert bucket.days_with_calories == 3
    assert bucket.n_complete == 2


# --- §3.3 weekly TDEE -----------------------------------------------------


def test_tdee_divides_by_actual_elapsed_days_not_seven():
    """ACCEPTANCE: with week 11 excluded, week 12's TDEE is computed against
    week 10's midpoint using the real day count.

    -1.0kg over 14 days at 2200 kcal/day is 2750, not the 3300 a hardcoded
    divisor of 7 would report.
    """
    records = [
        *week_records(10, weight=90.0, calories=2200.0),
        # Week 11: only two complete days -> 'low' confidence -> excluded.
        *week_records(11, weight=89.5, calories=2200.0, days=2),
        *week_records(12, weight=89.0, calories=2200.0),
    ]
    series = weekly_tdee_series(bucket_daily_logs(records))

    assert [w.confidence for w in series] == [CONFIDENCE_GOOD, CONFIDENCE_GOOD]
    week12 = series[1]
    assert week12.interval_days == 14
    assert abs(week12.tdee - 2750.0) < 1e-6
    assert abs(week12.tdee - 3300.0) > 500  # what dividing by 7 would have given


def test_interval_beyond_a_fortnight_returns_none():
    """ACCEPTANCE: a 21-day gap returns None rather than a confidently wrong
    number."""
    records = [
        *week_records(10, weight=90.0, calories=2200.0),
        *week_records(11, weight=89.7, calories=2200.0, days=2),
        *week_records(12, weight=89.4, calories=2200.0, days=2),
        *week_records(13, weight=88.5, calories=2200.0),
    ]
    series = weekly_tdee_series(bucket_daily_logs(records))

    assert len(series) == 2
    assert series[1].interval_days == 21
    assert series[1].tdee is None


def test_losing_weight_raises_tdee_above_intake():
    """Sign check -- do not 'simplify' this away."""
    losing = [
        *week_records(0, weight=90.0, calories=2200.0),
        *week_records(1, weight=89.5, calories=2200.0),
    ]
    gaining = [
        *week_records(0, weight=90.0, calories=2200.0),
        *week_records(1, weight=90.5, calories=2200.0),
    ]
    assert weekly_tdee_series(bucket_daily_logs(losing))[1].tdee > 2200.0
    assert weekly_tdee_series(bucket_daily_logs(gaining))[1].tdee < 2200.0


def test_first_usable_bucket_has_no_predecessor():
    series = weekly_tdee_series(bucket_daily_logs(week_records(0, weight=90.0, calories=2200.0)))
    assert len(series) == 1
    assert series[0].tdee is None


def test_fair_weeks_participate_but_low_weeks_never_do():
    records = [
        *week_records(0, weight=90.0, calories=2200.0),
        *week_records(1, weight=89.5, calories=2200.0, days=4),  # fair
        *week_records(2, weight=89.0, calories=2200.0, days=3),  # low
    ]
    series = weekly_tdee_series(bucket_daily_logs(records))
    assert [w.confidence for w in series] == [CONFIDENCE_GOOD, CONFIDENCE_FAIR]


def test_zero_or_negative_interval_returns_none():
    bucket = bucket_daily_logs(week_records(0, weight=90.0, calories=2200.0))[0]
    assert weekly_tdee(bucket, bucket) is None


def test_custom_kcal_per_kg_is_honoured():
    records = [
        *week_records(0, weight=90.0, calories=2200.0),
        *week_records(1, weight=89.0, calories=2200.0),
    ]
    buckets = bucket_daily_logs(records)
    default = weekly_tdee_series(buckets)[1].tdee
    custom = weekly_tdee_series(buckets, kcal_per_kg=7000.0)[1].tdee
    assert default != custom
    assert abs(custom - (2200.0 + 7000.0 / 7)) < 1e-6


# --- §3.4 headline --------------------------------------------------------


def _n_good_weeks(n: int) -> list[DailyRecord]:
    records: list[DailyRecord] = []
    weight = 94.0
    for week in range(n):
        records.extend(week_records(week, weight=weight, calories=2200.0))
        weight -= 0.4
    return records


def test_headline_gates_on_good_weeks_not_calendar_age():
    """Ten calendar weeks holding three good ones must NOT produce a headline."""
    records: list[DailyRecord] = []
    weight = 94.0
    for week in range(10):
        complete = 7 if week in (0, 4, 9) else 2
        records.extend(week_records(week, weight=weight, calories=2200.0, days=complete))
        weight -= 0.4

    series = weekly_tdee_series(bucket_daily_logs(records))
    headline = headline_tdee(series)

    assert headline.value is None
    assert headline.reason == "insufficient_data"
    assert headline.need == 6
    assert headline.have < 6


def test_headline_appears_once_the_rolling_window_is_full():
    # 7 good weeks -> 6 of them carry a TDEE (the first has no predecessor).
    series = weekly_tdee_series(bucket_daily_logs(_n_good_weeks(7)))
    headline = headline_tdee(series)

    assert headline.have == 6
    assert headline.value is not None
    assert abs(headline.value - (2200.0 + 0.4 * 7700.0 / 7)) < 1e-6


def test_headline_uses_only_the_most_recent_window():
    series = weekly_tdee_series(bucket_daily_logs(_n_good_weeks(12)))
    assert headline_tdee(series, rolling_weeks=3).value is not None
    assert headline_tdee(series, rolling_weeks=3).need == 3


def test_headline_excludes_fair_weeks():
    records = [
        *_n_good_weeks(6),
        *week_records(6, weight=91.0, calories=2200.0, days=4),  # fair
    ]
    series = weekly_tdee_series(bucket_daily_logs(records))
    assert any(w.confidence == CONFIDENCE_FAIR for w in series)
    # 6 good weeks, of which the first has no predecessor -> only 5 usable.
    assert headline_tdee(series).value is None
    assert headline_tdee(series).have == 5
