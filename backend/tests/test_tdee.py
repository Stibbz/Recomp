"""BUILD_SPEC §3.2 - §3.4 / §11 Phase 2 acceptance."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.services.tdee import (
    CONFIDENCE_FAIR,
    CONFIDENCE_GOOD,
    CONFIDENCE_LOW,
    SEED_KCAL_PER_KG,
    STATE_COUNTED,
    STATE_EXCLUDED_AUTO,
    STATE_EXCLUDED_MANUAL,
    NOTE_BEYOND_PACE,
    NOTE_SETTLING_WATER,
    STATE_SUSPECT,
    DailyRecord,
    bucket_daily_logs,
    classify_cells,
    complete_intake_days,
    estimate_tdee,
    inflation_factor,
    opening_window,
    robust_sigma,
    suspect_move_kg,
    theil_sen,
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


def test_confidence_describes_coverage_but_gates_nothing():
    """It used to decide whether a week counted at all. Now it only labels how
    well the week was logged -- see the §3.4 correction."""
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
        # Week 11 was logged for food but never weighed, so it has no midpoint
        # to measure against and the next week reaches back past it.
        *week_records(11, weight=None, calories=2200.0),
        *week_records(12, weight=89.0, calories=2200.0),
    ]
    series = weekly_tdee_series(bucket_daily_logs(records))

    assert series[1].tdee is None  # no weigh-ins, so no anchor
    week12 = series[2]
    assert week12.interval_days == 14
    assert abs(week12.tdee - 2750.0) < 1e-6
    assert abs(week12.tdee - 3300.0) > 500  # what dividing by 7 would have given


def test_interval_beyond_a_fortnight_returns_none():
    """ACCEPTANCE: a 21-day gap returns None rather than a confidently wrong
    number."""
    records = [
        *week_records(10, weight=90.0, calories=2200.0),
        *week_records(11, weight=None, calories=2200.0),
        *week_records(12, weight=None, calories=2200.0),
        *week_records(13, weight=88.5, calories=2200.0),
    ]
    series = weekly_tdee_series(bucket_daily_logs(records))

    assert series[3].interval_days == 21
    assert series[3].tdee is None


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


def test_no_week_is_dropped_for_being_thinly_logged():
    """A week logged Mon/Thu/Fri still appears and still carries a figure. The
    old rule discarded it entirely, taking three good weigh-ins with it."""
    records = [
        *week_records(0, weight=90.0, calories=2200.0),
        *week_records(1, weight=89.5, calories=2200.0, days=4),  # fair
        *week_records(2, weight=89.0, calories=2200.0, days=3),  # low
    ]
    series = weekly_tdee_series(bucket_daily_logs(records))

    assert [w.confidence for w in series] == [
        CONFIDENCE_GOOD,
        CONFIDENCE_FAIR,
        CONFIDENCE_LOW,
    ]
    assert all(w.tdee is not None for w in series[1:])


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


# --- §3.4 the span-based estimate ----------------------------------------

TODAY = date(2026, 9, 9)


def _days(
    n: int,
    *,
    start: date,
    first_weight: float,
    kg_per_day: float,
    calories: float | None = 2100.0,
) -> list[DailyRecord]:
    return [
        DailyRecord(
            date=start + timedelta(days=i),
            weight_kg=first_weight + kg_per_day * i,
            calories=calories,
        )
        for i in range(n)
    ]


def test_two_weigh_ins_and_one_intake_day_still_produce_a_number():
    """The live case this change exists for. The old rule returned nothing here
    and kept returning nothing for six weeks."""
    records = [
        DailyRecord(date=date(2026, 9, 8), weight_kg=95.8, calories=1813.8),
        DailyRecord(date=TODAY, weight_kg=95.6, calories=None),
    ]

    estimate = estimate_tdee(records, TODAY, seed_weight_kg=95.8)

    assert estimate.value is not None
    assert estimate.weigh_ins == 2
    assert estimate.intake_days == 1
    # A 0.2kg overnight swing implies an absurd TDEE on its own; the seed holds
    # the shown number down until the weigh-ins earn their say.
    assert estimate.measured_value > 3000
    assert 2500 < estimate.value < 2900
    assert estimate.trust < 0.01


def test_the_estimate_converges_on_the_measurement():
    """Trust rises and the shown value leaves the seed behind as data lands."""
    seed = 95.0
    start = TODAY - timedelta(days=41)
    records = _days(42, start=start, first_weight=95.0, kg_per_day=-0.065)

    early = estimate_tdee(records[:7], start + timedelta(days=6), seed_weight_kg=seed)
    late = estimate_tdee(records, TODAY, seed_weight_kg=seed)

    assert late.trust > early.trust
    assert late.margin < early.margin
    # 0.065 kg/day at 7700 kcal/kg on top of 2100 intake.
    assert abs(late.measured_value - 2600) < 60
    assert abs(late.value - late.measured_value) < abs(early.value - early.measured_value)


def test_todays_calories_never_count():
    records = [
        DailyRecord(date=TODAY - timedelta(days=1), weight_kg=95.0, calories=2100.0),
        DailyRecord(date=TODAY, weight_kg=94.9, calories=900.0),
    ]
    assert [r.date for r in complete_intake_days(records, TODAY)] == [
        TODAY - timedelta(days=1)
    ]


def test_implausible_intake_days_never_count():
    records = [
        DailyRecord(date=date(2026, 9, 1), calories=400.0),  # a part-logged day
        DailyRecord(date=date(2026, 9, 2), calories=9000.0),  # a unit mistake
        DailyRecord(date=date(2026, 9, 3), calories=2100.0),
    ]
    assert [r.date for r in complete_intake_days(records, TODAY)] == [date(2026, 9, 3)]


def test_a_thinly_logged_week_still_moves_the_needle():
    """Mon/Thu/Fri contributes three weigh-ins. The old rule contributed none."""
    monday = TODAY - timedelta(days=6)
    records = [
        DailyRecord(date=monday + timedelta(days=i), weight_kg=95.0 - 0.1 * i,
                    calories=2100.0)
        for i in (0, 3, 4)
    ]
    assert estimate_tdee(records, TODAY, seed_weight_kg=95.0).weigh_ins == 3


def test_a_bad_reading_barely_moves_the_robust_slope():
    """One 5kg outlier has huge leverage in a least-squares fit. Theil-Sen is
    the reason the number does not lurch while you go and switch it off."""
    start = TODAY - timedelta(days=20)
    clean = _days(21, start=start, first_weight=95.0, kg_per_day=-0.05)
    spoiled = list(clean)
    spoiled[10] = DailyRecord(date=start + timedelta(days=10), weight_kg=90.0,
                              calories=2100.0)

    good = estimate_tdee(clean, TODAY, seed_weight_kg=95.0)
    bad = estimate_tdee(spoiled, TODAY, seed_weight_kg=95.0)

    assert abs(bad.measured_value - good.measured_value) < 100


def test_theil_sen_matches_least_squares_at_two_points():
    slope, intercept = theil_sen([(0, 95.0), (10, 94.0)])
    assert abs(slope - (-0.1)) < 1e-9
    assert abs(intercept - 95.0) < 1e-9


def test_robust_sigma_falls_back_when_it_cannot_be_measured():
    """Two points lie exactly on their own line; zero residuals are not
    evidence of a perfect scale."""
    assert robust_sigma([0.0, 0.0]) == 0.5
    assert robust_sigma([0.0, 0.0, 0.0]) == 0.5
    assert robust_sigma([-1.0, 0.0, 1.0]) > 0.5


def test_measured_noise_cannot_go_below_the_scale_resolution():
    """Floating-point dust on a near-linear run would otherwise drive the margin
    to zero and light the trust bar up on a handful of readings."""
    assert robust_sigma([1e-14, -1e-14, 2e-14, -2e-14]) == 0.1


def test_autocorrelation_widens_the_margin():
    """Weigh-ins are not independent, so the textbook error is too tight."""
    assert inflation_factor(None) == 1.5
    assert inflation_factor(0.0) == 1.0
    assert inflation_factor(0.5) > 1.7
    # Clamped, so a pathological estimate cannot blow the margin up.
    assert inflation_factor(0.99) == inflation_factor(0.9)


def test_excluding_a_day_changes_the_estimate():
    start = TODAY - timedelta(days=13)
    records = _days(14, start=start, first_weight=95.0, kg_per_day=-0.05)
    before = estimate_tdee(records, TODAY, seed_weight_kg=95.0)

    switched_off = [
        DailyRecord(date=r.date, weight_kg=r.weight_kg, calories=r.calories,
                    calories_excluded=r.date == start + timedelta(days=5))
        for r in records
    ]
    after = estimate_tdee(switched_off, TODAY, seed_weight_kg=95.0)

    assert after.intake_days == before.intake_days - 1


def test_data_older_than_the_window_is_left_out():
    start = TODAY - timedelta(days=120)
    records = _days(121, start=start, first_weight=101.0, kg_per_day=-0.05)
    estimate = estimate_tdee(records, TODAY, window_days=56, seed_weight_kg=95.0)

    assert estimate.weigh_ins == 57
    assert estimate.span_days == 57


def test_losing_weight_still_puts_tdee_above_intake():
    """Sign check, span-based edition."""
    start = TODAY - timedelta(days=20)
    losing = _days(21, start=start, first_weight=95.0, kg_per_day=-0.05)
    gaining = _days(21, start=start, first_weight=95.0, kg_per_day=+0.05)

    assert estimate_tdee(losing, TODAY, seed_weight_kg=95.0).measured_value > 2100
    assert estimate_tdee(gaining, TODAY, seed_weight_kg=95.0).measured_value < 2100


def test_the_seed_matches_the_source_spreadsheet():
    """13 kcal per lb of bodyweight, which is what the sheet starts everyone at."""
    assert abs(SEED_KCAL_PER_KG - 28.66) < 0.01
    estimate = estimate_tdee([], TODAY, seed_weight_kg=95.0)
    assert abs(estimate.value - 2725) < 25
    assert estimate.measured_value is None


# --- cell classification --------------------------------------------------


def test_ordinary_opening_movement_is_not_called_suspicious():
    """ACCEPTANCE: the mark hunts bad data, not water.

    95.8 -> 95.6 -> 94.7 in the opening fortnight is a diet starting. Every one
    of those moves is under the flat 1.5kg/day bar, so none of them earns a
    mark -- marking them taught the user to distrust the mark itself.
    """
    start = date(2026, 9, 8)
    records = [
        DailyRecord(date=start, weight_kg=95.8, calories=1813.8),
        DailyRecord(date=start + timedelta(days=1), weight_kg=95.6),
        DailyRecord(date=start + timedelta(days=2), weight_kg=94.7),
    ]

    states = classify_cells(records, TODAY, goal_start=start)

    assert [s.weight_state for s in states] == [STATE_COUNTED] * 3


def test_a_settling_fortnight_marks_only_a_move_no_body_makes():
    """Above 1.5kg in a day it stops being water and starts being a different
    scale, clothes on, or a mistyped digit."""
    start = date(2026, 9, 8)
    records = [
        DailyRecord(date=start, weight_kg=95.8, calories=1813.8),
        DailyRecord(date=start + timedelta(days=1), weight_kg=93.9),
    ]

    states = classify_cells(records, TODAY, goal_start=start)

    assert states[1].weight_state == STATE_SUSPECT
    assert states[1].weight_note == NOTE_SETTLING_WATER


def test_the_settling_window_is_judged_from_when_logging_began():
    """A goal set to start next Monday does not stop the scale moving this week,
    so the lenient early rule follows the diet change, not the calendar."""
    logging_began = date(2026, 9, 8)
    records = [
        DailyRecord(date=logging_began, weight_kg=95.8, calories=1813.8),
        DailyRecord(date=logging_began + timedelta(days=1), weight_kg=94.5),
    ]

    states = classify_cells(records, TODAY, goal_start=date(2026, 9, 14))

    # 1.3kg overnight: inside the settling window that is under the bar. Judged
    # by the settled rule it would have been marked.
    assert states[1].weight_state == STATE_COUNTED


def test_after_the_fortnight_a_kilo_is_ordinary_and_two_is_not():
    """ACCEPTANCE: the product's own line. A sharp water swing passes; a move no
    diet and no water together explain gets the mark."""
    start = date(2026, 7, 1)

    def overnight(drop: float) -> str:
        settled = start + timedelta(days=40)
        records = [
            # A run of real weigh-ins so the measured pace exists at all.
            *_days(30, start=start, first_weight=95.0, kg_per_day=-0.05),
            DailyRecord(date=settled, weight_kg=93.0),
            DailyRecord(date=settled + timedelta(days=1), weight_kg=93.0 - drop),
        ]
        states = {s.date: s for s in classify_cells(records, TODAY, goal_start=start)}
        return states[settled + timedelta(days=1)].weight_state

    assert overnight(1.0) == STATE_COUNTED
    assert overnight(2.0) == STATE_SUSPECT


def test_the_settled_mark_names_the_pace_as_its_reason():
    start = date(2026, 7, 1)
    settled = start + timedelta(days=40)
    records = [
        *_days(30, start=start, first_weight=95.0, kg_per_day=-0.05),
        DailyRecord(date=settled, weight_kg=93.0),
        DailyRecord(date=settled + timedelta(days=1), weight_kg=90.5),
    ]

    states = {s.date: s for s in classify_cells(records, TODAY, goal_start=start)}

    assert states[settled + timedelta(days=1)].weight_note == NOTE_BEYOND_PACE


def test_the_allowance_grows_with_the_root_of_the_gap_not_linearly():
    """Water wanders back and forth rather than accumulating, so a week's gap
    tolerates about four kilos, not ten."""
    assert suspect_move_kg(1, 0.0) == pytest.approx(1.5)
    assert suspect_move_kg(4, 0.0) == pytest.approx(3.0)
    # The measured pace rides on top, and that part IS linear.
    assert suspect_move_kg(4, -0.05) == pytest.approx(3.2)


def test_a_tight_run_of_readings_cannot_start_marking_wobble():
    """3-sigma on a near-perfect line is a few hundred grams. The floor is what
    stops that becoming a mark on every ordinary day."""
    start = date(2026, 7, 1)
    records = [
        *_days(20, start=start, first_weight=95.0, kg_per_day=-0.05),
    ]
    # One reading half a kilo off an otherwise perfect line.
    off = records[15]
    records[15] = DailyRecord(
        date=off.date, weight_kg=off.weight_kg + 0.5, calories=off.calories
    )

    states = classify_cells(records, TODAY, goal_start=start)

    assert all(s.weight_state == STATE_COUNTED for s in states)


def test_a_steady_early_loss_is_not_called_water():
    start = date(2026, 9, 1)
    records = _days(8, start=start, first_weight=95.0, kg_per_day=-0.05)
    states = classify_cells(records, TODAY, goal_start=start)
    assert all(s.weight_state == STATE_COUNTED for s in states)


def test_cells_report_why_they_are_not_counted():
    records = [
        DailyRecord(date=date(2026, 9, 6), weight_kg=95.0, calories=400.0),
        DailyRecord(date=date(2026, 9, 7), weight_kg=95.0, calories=1000.0),
        DailyRecord(date=date(2026, 9, 8), weight_kg=95.0, calories=2100.0,
                    calories_excluded=True),
        DailyRecord(date=TODAY, weight_kg=95.0, calories=2100.0),
    ]
    states = {s.date: s for s in classify_cells(records, TODAY)}

    assert states[date(2026, 9, 6)].calories_state == STATE_EXCLUDED_AUTO
    assert states[date(2026, 9, 7)].calories_state == STATE_SUSPECT
    assert states[date(2026, 9, 8)].calories_state == STATE_EXCLUDED_MANUAL
    # Today is still being eaten.
    assert states[TODAY].calories_state == STATE_EXCLUDED_AUTO
    assert states[TODAY].calories_note == "today is not finished"


def test_a_manually_excluded_weight_reports_as_such():
    records = [
        DailyRecord(date=date(2026, 9, 7), weight_kg=95.0, weight_excluded=True),
        DailyRecord(date=date(2026, 9, 8), weight_kg=95.0),
    ]
    states = classify_cells(records, TODAY)
    assert states[0].weight_state == STATE_EXCLUDED_MANUAL


# --- the opening fortnight ------------------------------------------------


def test_the_opening_fortnight_suggests_the_average_it_actually_weighed():
    """A start weight typed from one morning inside a settling fortnight is as
    likely to be the peak as the floor. The average is the better anchor, and
    the suggestion has to move in whichever direction the data says."""
    start = TODAY - timedelta(days=20)
    records = _days(14, start=start, first_weight=95.8, kg_per_day=-0.15)

    window = opening_window(records, TODAY, goal_start=start, stated_start_kg=95.0)

    assert window.weigh_ins == 14
    assert window.min_weight_kg == pytest.approx(93.85)
    assert window.max_weight_kg == pytest.approx(95.8)
    assert window.suggested_start_kg == pytest.approx(94.8)
    assert window.complete is True


def test_a_start_weight_the_fortnight_agrees_with_is_left_alone():
    start = date(2026, 9, 1)
    records = _days(14, start=start, first_weight=95.0, kg_per_day=0.0)
    window = opening_window(records, TODAY, goal_start=start, stated_start_kg=95.0)
    assert window.suggested_start_kg is None


def test_too_few_opening_weigh_ins_suggest_nothing():
    """Two readings taken on a swing ARE the swing."""
    start = date(2026, 9, 1)
    records = _days(3, start=start, first_weight=95.8, kg_per_day=-0.6)
    window = opening_window(records, TODAY, goal_start=start, stated_start_kg=95.0)
    assert window.weigh_ins == 3
    assert window.mean_weight_kg is not None
    assert window.suggested_start_kg is None


def test_a_switched_off_weigh_in_does_not_argue_back_into_the_average():
    start = date(2026, 9, 1)
    records = [
        *_days(6, start=start, first_weight=95.0, kg_per_day=0.0),
        DailyRecord(date=start + timedelta(days=6), weight_kg=110.0,
                    weight_excluded=True),
    ]
    window = opening_window(records, TODAY, goal_start=start, stated_start_kg=94.0)
    assert window.weigh_ins == 6
    assert window.suggested_start_kg == pytest.approx(95.0)


def test_a_still_running_fortnight_says_so():
    start = TODAY - timedelta(days=3)
    records = _days(4, start=start, first_weight=95.0, kg_per_day=-0.1)
    window = opening_window(records, TODAY, goal_start=start, stated_start_kg=95.0)
    assert window.complete is False


def test_the_opening_window_starts_where_the_marks_did():
    """A goal dated next Monday does not stop the scale moving this week, so
    `classify_cells` anchors on the first weigh-in -- and this has to describe
    the same fortnight or it explains marks it never saw."""
    logging_began = date(2026, 9, 8)
    records = _days(3, start=logging_began, first_weight=95.8, kg_per_day=-0.55)

    window = opening_window(
        records,
        TODAY,
        goal_start=date(2026, 9, 14),
        stated_start_kg=95.0,
    )

    assert window.start == logging_began
    assert window.end == logging_began + timedelta(days=13)
    assert window.weigh_ins == 3


def test_no_goal_means_no_opening_window():
    records = _days(14, start=date(2026, 9, 1), first_weight=95.0, kg_per_day=-0.1)
    assert opening_window(records, TODAY, goal_start=None) is None
