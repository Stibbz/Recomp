"""BUILD_SPEC §3.5 / §11 Phase 2 acceptance."""

from __future__ import annotations

from datetime import date, timedelta

from app.services.goalline import (
    Anchor,
    build_anchors,
    goal_series,
    goal_weight_at,
    segments,
    week_of,
)

from .conftest import SEED_START_DATE


def _anchors(seed_goal) -> list[Anchor]:
    return build_anchors(
        start_weight_kg=seed_goal["start_weight_kg"],
        start_date=seed_goal["start_date"],
        target_weight_kg=seed_goal["target_weight_kg"],
        target_date=seed_goal["target_date"],
        checkpoints=seed_goal["checkpoints"],
    )


def test_week_of_is_zero_indexed():
    assert week_of(SEED_START_DATE, SEED_START_DATE) == 0
    assert week_of(SEED_START_DATE + timedelta(days=6), SEED_START_DATE) == 0
    assert week_of(SEED_START_DATE + timedelta(days=7), SEED_START_DATE) == 1
    assert week_of(SEED_START_DATE - timedelta(days=1), SEED_START_DATE) == -1


def test_target_date_lands_on_the_final_checkpoint_week(seed_goal):
    # 2026-09-14 -> 2027-07-05 is exactly 294 days = 42 weeks.
    assert week_of(seed_goal["target_date"], seed_goal["start_date"]) == 42


def test_goal_line_passes_through_every_checkpoint(seed_goal):
    """ACCEPTANCE: 88.5 / 83.5 / 80.5 at weeks 14 / 28 / 42, within 0.05kg."""
    anchors = _anchors(seed_goal)
    assert goal_weight_at(anchors, 0) == 94.0
    assert abs(goal_weight_at(anchors, 14) - 88.5) < 0.05
    assert abs(goal_weight_at(anchors, 28) - 83.5) < 0.05
    assert abs(goal_weight_at(anchors, 42) - 80.5) < 0.05


def test_implied_segment_rates_match_the_spec(seed_goal):
    """ACCEPTANCE: -0.430% / -0.415% / -0.261% per week, to three decimals."""
    rates = [seg.weekly_rate * 100 for seg in segments(_anchors(seed_goal))]
    assert len(rates) == 3
    for actual, expected in zip(rates, [-0.430, -0.415, -0.261]):
        assert abs(actual - expected) < 0.0005


def test_a_flat_rate_would_have_missed_the_finish(seed_goal):
    """Guards the §3.5 correction: the divergence a stored rate would introduce
    is large, and in the direction that tells you you are behind when you are
    exactly on plan."""
    anchors = _anchors(seed_goal)
    flat_half_pct = 94.0 * (1 - 0.005) ** 42
    assert abs(goal_weight_at(anchors, 42) - flat_half_pct) > 4.0


def test_target_is_not_duplicated_when_a_checkpoint_sits_on_it(seed_goal):
    anchors = _anchors(seed_goal)
    assert [a.week for a in anchors] == [0, 14, 28, 42]


def test_target_is_appended_when_no_checkpoint_sits_on_it(seed_goal):
    anchors = build_anchors(
        start_weight_kg=94.0,
        start_date=seed_goal["start_date"],
        target_weight_kg=80.5,
        target_date=seed_goal["target_date"],
        checkpoints=[(14, 88.5)],
    )
    assert [a.week for a in anchors] == [0, 14, 42]


def test_degenerates_to_a_single_geometric_segment_without_checkpoints(seed_goal):
    """With no intermediate checkpoints this is exactly the handover's original
    formula, so nothing is lost for a simpler goal."""
    anchors = build_anchors(
        start_weight_kg=94.0,
        start_date=seed_goal["start_date"],
        target_weight_kg=80.5,
        target_date=seed_goal["target_date"],
        checkpoints=[],
    )
    assert len(segments(anchors)) == 1
    rate = (80.5 / 94.0) ** (1 / 42) - 1
    assert abs(goal_weight_at(anchors, 20) - 94.0 * (1 + rate) ** 20) < 1e-9


def test_checkpoints_without_a_target_weight_are_not_anchors(seed_goal):
    anchors = build_anchors(
        start_weight_kg=94.0,
        start_date=seed_goal["start_date"],
        target_weight_kg=80.5,
        target_date=seed_goal["target_date"],
        checkpoints=[(4, None), (14, 88.5), (18, None)],
    )
    assert [a.week for a in anchors] == [0, 14, 42]


def test_line_is_flat_past_the_final_anchor_and_absent_before_week_zero(seed_goal):
    anchors = _anchors(seed_goal)
    assert goal_weight_at(anchors, 50) == 80.5
    assert goal_weight_at(anchors, -1) is None


def test_line_is_monotonic_across_segment_joins(seed_goal):
    anchors = _anchors(seed_goal)
    values = [goal_weight_at(anchors, w) for w in range(0, 43)]
    assert all(b <= a for a, b in zip(values, values[1:]))


def test_goal_series_aligns_to_the_date_axis(seed_goal):
    days = [SEED_START_DATE + timedelta(days=i) for i in range(15)]
    series = goal_series(_anchors(seed_goal), SEED_START_DATE, days)
    assert len(series) == 15
    assert series[0] == (SEED_START_DATE, 94.0)
    # Fractional weeks, so the line is smooth rather than a weekly staircase.
    assert series[1][1] is not None and series[1][1] < 94.0


def test_goal_series_is_undefined_before_the_start_date():
    anchors = [Anchor(week=0, weight_kg=94.0), Anchor(week=42, weight_kg=80.5)]
    before = date(2026, 9, 13)
    series = goal_series(anchors, SEED_START_DATE, [before])
    assert series == [(before, None)]
