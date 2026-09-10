"""Mandatory check-ins: the plan's own anchors, asked for on their dates."""

from __future__ import annotations

from datetime import date, timedelta

from app.services.checkins import (
    KIND_CHECKPOINT,
    KIND_START,
    KIND_TARGET,
    STATUS_DONE,
    STATUS_DUE,
    STATUS_OVERDUE,
    STATUS_UPCOMING,
    EntryFacts,
    next_action,
    schedule,
)

START = date(2026, 1, 5)
TARGET = START + timedelta(days=7 * 42)


def build(
    *,
    today: date,
    entries: list[EntryFacts] | None = None,
    checkpoints: list[tuple[int, int, float | None]] | None = None,
    trend: dict[date, float | None] | None = None,
    weights: dict[date, float] | None = None,
):
    return schedule(
        start_date=START,
        start_weight_kg=95.0,
        target_date=TARGET,
        target_weight_kg=83.0,
        checkpoints=checkpoints if checkpoints is not None else [(1, 14, 90.0), (2, 28, 86.0)],
        entries=entries or [],
        today=today,
        trend_by_date=trend,
        weights_by_date=weights,
    )


def test_every_anchor_the_plan_defines_gets_a_check_in():
    out = build(today=START)

    assert [c.kind for c in out] == [
        KIND_START,
        KIND_CHECKPOINT,
        KIND_CHECKPOINT,
        KIND_TARGET,
    ]
    assert [c.week for c in out] == [0, 14, 28, 42]
    assert [c.date for c in out] == [
        START,
        START + timedelta(days=7 * 14),
        START + timedelta(days=7 * 28),
        TARGET,
    ]


def test_a_check_in_reports_on_the_period_not_the_week():
    """A checkpoint is never about how the week went. It is the stretch since
    the last anchor, which is what makes a photo at it worth taking."""
    out = build(today=START)
    assert [c.period_weeks for c in out] == [0, 14, 14, 14]


def test_an_entry_near_the_date_satisfies_the_anchor():
    day = START + timedelta(days=7 * 14)
    out = build(
        today=day + timedelta(days=30),
        entries=[EntryFacts(id=7, date=day - timedelta(days=2), photos=3)],
    )

    week14 = out[1]
    assert week14.status == STATUS_DONE
    assert week14.entry_id == 7
    assert week14.entry_date == day - timedelta(days=2)
    assert week14.photos == 3


def test_an_entry_too_far_from_the_date_does_not_count():
    day = START + timedelta(days=7 * 14)
    out = build(
        today=day + timedelta(days=30),
        entries=[EntryFacts(id=7, date=day - timedelta(days=9), photos=3)],
    )
    assert out[1].status == STATUS_OVERDUE
    assert out[1].entry_id is None


def test_one_entry_cannot_satisfy_two_anchors():
    """Two checkpoints a few days apart is unusual but legal, and one busy
    weekend is still one measurement."""
    day = START + timedelta(days=7 * 14)
    out = build(
        today=day + timedelta(days=60),
        checkpoints=[(1, 14, 90.0), (2, 15, 89.5)],
        entries=[EntryFacts(id=7, date=day, photos=1)],
    )

    assert out[1].entry_id == 7
    assert out[2].entry_id is None


def test_the_status_runs_upcoming_then_due_then_overdue():
    day = START + timedelta(days=7 * 14)

    def status_on(when: date) -> str:
        return build(today=when)[1].status

    assert status_on(day - timedelta(days=10)) == STATUS_UPCOMING
    # Notice starts before the date: photos and a tape need planning.
    assert status_on(day - timedelta(days=3)) == STATUS_DUE
    assert status_on(day) == STATUS_DUE
    assert status_on(day + timedelta(days=3)) == STATUS_DUE
    assert status_on(day + timedelta(days=4)) == STATUS_OVERDUE


def test_the_weight_is_filled_from_the_measurement_never_typed():
    day = START + timedelta(days=7 * 14)
    out = build(today=day, trend={day: 90.4})

    assert out[1].measured_weight_kg == 90.4
    # And the plan's own number stays separate from what the body did.
    assert out[1].target_weight_kg == 90.0


def test_a_raw_weigh_in_stands_in_before_the_trend_exists():
    out = build(today=START, weights={START: 95.6})
    assert out[0].measured_weight_kg == 95.6


def test_a_future_anchor_has_no_measurement():
    out = build(today=START, trend={TARGET: 83.0})
    assert out[-1].measured_weight_kg is None


def test_overdue_beats_due_because_a_missed_photo_cannot_be_retaken():
    """Week 14 is missed and week 28 is due today. It keeps asking about 14:
    that photo cannot be taken in week 28."""
    day = START + timedelta(days=7 * 14)
    out = build(
        today=START + timedelta(days=7 * 28),
        entries=[EntryFacts(id=1, date=START, photos=3)],
    )

    action = next_action(out)
    assert action is not None
    assert action.week == 14
    assert action.status == STATUS_OVERDUE
    assert out[2].status == STATUS_DUE
    assert out[2].date == START + timedelta(days=7 * 28)
    assert day < out[2].date


def test_nothing_to_do_when_every_anchor_is_met_or_far_off():
    out = build(
        today=START + timedelta(days=7 * 4),
        entries=[EntryFacts(id=1, date=START, photos=3)],
    )
    assert out[0].status == STATUS_DONE
    assert all(c.status in (STATUS_DONE, STATUS_UPCOMING) for c in out)
    assert next_action(out) is None


def test_a_checkpoint_past_the_target_week_is_not_scheduled():
    out = build(today=START, checkpoints=[(1, 14, 90.0), (2, 99, 70.0)])
    assert [c.week for c in out] == [0, 14, 42]
