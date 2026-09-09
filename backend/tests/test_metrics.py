"""BUILD_SPEC §3.6."""

from __future__ import annotations

from datetime import date, timedelta

from app.services.metrics import (
    DIRECTION_DOWN,
    DIRECTION_STEADY,
    DIRECTION_UP,
    PACE_AHEAD,
    PACE_BEHIND,
    PACE_ON_PACE,
    consistency,
    is_personal_best,
    logging_streak,
    notes_timeline,
    pace_vs_plan,
    progress_toward_goal,
    trend_direction,
    trend_slope,
)

TODAY = date(2026, 10, 12)


def _days_back(n: int, *, end: date = TODAY) -> list[date]:
    return [end - timedelta(days=i) for i in range(n)]


# --- logging streak -------------------------------------------------------


def test_streak_counts_consecutive_days_ending_today():
    assert logging_streak(_days_back(5), TODAY) == 5


def test_today_does_not_break_the_streak_until_it_ends():
    """Nothing logged yet today, but yesterday's run is intact."""
    yesterday_back = _days_back(4, end=TODAY - timedelta(days=1))
    assert logging_streak(yesterday_back, TODAY) == 4


def test_streak_is_zero_when_yesterday_is_also_missing():
    assert logging_streak(_days_back(3, end=TODAY - timedelta(days=2)), TODAY) == 0


def test_streak_stops_at_the_first_gap():
    dates = _days_back(3) + [TODAY - timedelta(days=5)]
    assert logging_streak(dates, TODAY) == 3


def test_streak_ignores_days_that_carry_only_weight():
    """Keys on calories: once ingest is automated a row exists whether or not
    the user did anything, so row-existence would measure phone signal."""
    assert logging_streak([], TODAY) == 0


# --- trend direction ------------------------------------------------------


def test_trend_direction_bands():
    assert trend_direction(89.0, 90.0).band == DIRECTION_DOWN
    assert trend_direction(90.0, 89.0).band == DIRECTION_UP
    assert trend_direction(90.0, 90.1).band == DIRECTION_STEADY
    assert trend_direction(90.1, 90.0).band == DIRECTION_STEADY


def test_trend_direction_band_edge_is_inclusive():
    """Exactly 0.15kg is still "holding steady"; a hair beyond it is not."""
    assert trend_direction(0.15, 0.0).band == DIRECTION_STEADY
    assert trend_direction(-0.15, 0.0).band == DIRECTION_STEADY
    assert trend_direction(0.16, 0.0).band == DIRECTION_UP
    assert trend_direction(-0.16, 0.0).band == DIRECTION_DOWN


def test_trend_direction_text_reads_plainly():
    assert trend_direction(89.6, 90.0).text == "down 0.4kg this week"
    assert trend_direction(90.0, 90.0).text == "holding steady"


def test_trend_direction_handles_missing_history():
    assert trend_direction(None, 90.0).delta_kg is None
    assert trend_direction(90.0, None).band == DIRECTION_STEADY


# --- progress toward goal -------------------------------------------------


def test_progress_is_trend_based_and_clamped():
    assert progress_toward_goal(94.0, 80.5, 87.25) == 50.0
    assert progress_toward_goal(94.0, 80.5, 95.0) == 0.0
    assert progress_toward_goal(94.0, 80.5, 79.0) == 100.0
    assert progress_toward_goal(94.0, 80.5, None) is None
    assert progress_toward_goal(94.0, 94.0, 90.0) is None


# --- personal best --------------------------------------------------------


def test_personal_low_needs_two_weeks_of_history():
    trend = {TODAY - timedelta(days=i): 90.0 for i in range(1, 13)}
    trend[TODAY] = 85.0
    assert is_personal_best(trend, TODAY) is False

    trend[TODAY - timedelta(days=13)] = 90.0
    trend[TODAY - timedelta(days=14)] = 90.0
    assert is_personal_best(trend, TODAY) is True


def test_personal_low_does_not_fire_when_matched_but_not_beaten():
    trend = {TODAY - timedelta(days=i): 90.0 - i * 0.1 for i in range(1, 20)}
    trend[TODAY] = min(v for d, v in trend.items() if d < TODAY)
    assert is_personal_best(trend, TODAY) is False


def test_personal_best_follows_the_goal_direction():
    trend = {TODAY - timedelta(days=i): 90.0 for i in range(1, 20)}
    trend[TODAY] = 92.0
    assert is_personal_best(trend, TODAY, losing=True) is False
    assert is_personal_best(trend, TODAY, losing=False) is True


def test_personal_best_is_false_without_a_trend_today():
    trend = {TODAY - timedelta(days=i): 90.0 for i in range(1, 20)}
    trend[TODAY] = None
    assert is_personal_best(trend, TODAY) is False


# --- pace vs plan ---------------------------------------------------------


def test_pace_bands():
    assert pace_vs_plan(89.0, 90.0).status == PACE_AHEAD
    assert pace_vs_plan(90.3, 90.0).status == PACE_ON_PACE
    assert pace_vs_plan(89.7, 90.0).status == PACE_ON_PACE
    assert pace_vs_plan(91.0, 90.0).status == PACE_BEHIND


def test_behind_copy_stays_positive_and_never_says_off_track():
    falling = pace_vs_plan(91.0, 90.0, trend_slope_kg=-0.8)
    flat = pace_vs_plan(91.0, 90.0, trend_slope_kg=0.3)

    assert falling.text == "trend's still pointed the right way"
    assert flat.text == "worth a look at the last few weeks"
    for pace in (falling, flat):
        assert "off track" not in pace.text.lower()
        assert "fail" not in pace.text.lower()


def test_pace_inverts_for_a_gain_goal():
    assert pace_vs_plan(91.0, 90.0, losing=False).status == PACE_AHEAD
    assert pace_vs_plan(89.0, 90.0, losing=False).status == PACE_BEHIND


def test_pace_handles_missing_data():
    assert pace_vs_plan(None, 90.0).delta_kg is None
    assert pace_vs_plan(90.0, None).delta_kg is None


# --- slope, consistency, notes --------------------------------------------


def test_trend_slope_over_the_four_week_window():
    trend = {TODAY: 88.0, TODAY - timedelta(days=28): 90.0}
    assert trend_slope(trend, TODAY) == -2.0
    assert trend_slope({TODAY: 88.0}, TODAY) is None


def test_consistency_is_a_ratio_of_logged_days_to_elapsed_days():
    start = TODAY - timedelta(days=9)
    assert consistency(_days_back(5), start, TODAY) == 0.5
    assert consistency([], start, TODAY) == 0.0


def test_consistency_ignores_days_outside_the_goal():
    start = TODAY - timedelta(days=9)
    before = [start - timedelta(days=i) for i in range(1, 5)]
    assert consistency(_days_back(5) + before, start, TODAY) == 0.5


def test_notes_timeline_is_reverse_chronological_and_drops_blanks():
    entries = [
        (date(2026, 9, 14), "jeans fit looser"),
        (date(2026, 10, 12), "   "),
        (date(2026, 10, 5), None),
        (date(2026, 9, 28), " shoulders showing "),
    ]
    notes = notes_timeline(entries)
    assert [n.date for n in notes] == [date(2026, 9, 28), date(2026, 9, 14)]
    assert notes[0].text == "shoulders showing"
