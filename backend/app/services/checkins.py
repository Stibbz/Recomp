"""Mandatory check-ins: the plan's own anchors, asked for on their dates.

A goal already names the dates that matter -- the start, every checkpoint, and
the target. Those are exactly the moments where a photo and a tape measure say
something a scale cannot, and the moments where a missed measurement can never
be taken again: week 14 only happens once. So they are not optional entries the
user might think to make; they are asked for, on the day, with some urgency.

Nothing here is stored. A check-in "satisfies" an anchor by falling near its
date, which means correcting a start date re-derives the whole schedule instead
of stranding rows that point at a week that moved -- the same reasoning that
keeps `week_number` off `ProgressEntry`.

Pure functions over plain data; no database access.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from .goalline import DAYS_PER_WEEK

#: How far from the anchor date a check-in still counts. Three days either way:
#: a Tuesday checkpoint met on the Sunday before is the same measurement, and
#: refusing it would only teach people to back-date.
CHECKIN_WINDOW_DAYS = 3

#: How long before the date the app starts asking. Photos and a tape need
#: planning -- morning light, the same mirror, an empty stomach.
CHECKIN_NOTICE_DAYS = 3

KIND_START = "start"
KIND_CHECKPOINT = "checkpoint"
KIND_TARGET = "target"

STATUS_DONE = "done"
STATUS_DUE = "due"
STATUS_OVERDUE = "overdue"
STATUS_UPCOMING = "upcoming"


@dataclass(frozen=True, slots=True)
class Checkin:
    kind: str
    label: str
    week: int
    date: date
    checkpoint_id: int | None
    #: What the plan says this anchor should weigh.
    target_weight_kg: float | None
    #: What the scale actually said around then -- the trend where there is one,
    #: so a single puffy morning cannot define a checkpoint. This is what the
    #: check-in form prefills; the user never types a weight the app already has.
    measured_weight_kg: float | None
    #: The entry that satisfied it, if any.
    entry_id: int | None
    entry_date: date | None
    photos: int
    status: str
    #: Negative once the date has passed. The urgency is a function of this.
    days_until: int
    #: Weeks since the previous anchor: what this check-in is a report on. A
    #: checkpoint is never about how the week went -- it is about the stretch
    #: since the last one.
    period_weeks: int


@dataclass(frozen=True, slots=True)
class EntryFacts:
    """The little a check-in schedule needs to know about a progress entry."""

    id: int
    date: date
    photos: int


def _status(anchor_date: date, today: date, satisfied: bool) -> str:
    if satisfied:
        return STATUS_DONE
    if today > anchor_date + timedelta(days=CHECKIN_WINDOW_DAYS):
        return STATUS_OVERDUE
    if today >= anchor_date - timedelta(days=CHECKIN_NOTICE_DAYS):
        return STATUS_DUE
    return STATUS_UPCOMING


def schedule(
    *,
    start_date: date,
    start_weight_kg: float,
    target_date: date,
    target_weight_kg: float,
    checkpoints: Sequence[tuple[int, int, float | None]],
    entries: Sequence[EntryFacts],
    today: date,
    trend_by_date: dict[date, float | None] | None = None,
    weights_by_date: dict[date, float] | None = None,
) -> list[Checkin]:
    """Every anchor the plan defines, in week order, with its check-in state.

    `checkpoints` is `(id, week_number, target_weight_kg)`. Each entry claims at
    most one anchor -- the nearest in date -- so one busy weekend cannot satisfy
    two checkpoints that happen to sit a fortnight apart.
    """
    final_week = (target_date - start_date).days // DAYS_PER_WEEK

    anchors: list[tuple[str, str, int, date, int | None, float | None]] = [
        (KIND_START, "Start", 0, start_date, None, start_weight_kg)
    ]
    for cp_id, week, weight in sorted(checkpoints, key=lambda c: c[1]):
        if week <= 0 or week >= final_week:
            continue
        anchors.append(
            (
                KIND_CHECKPOINT,
                f"Week {week}",
                week,
                start_date + timedelta(days=DAYS_PER_WEEK * week),
                cp_id,
                weight,
            )
        )
    anchors.append(
        (KIND_TARGET, "Target", final_week, target_date, None, target_weight_kg)
    )

    claimed: set[int] = set()
    out: list[Checkin] = []
    previous_week = 0

    for kind, label, week, when, cp_id, planned in anchors:
        match = _nearest(entries, when, claimed)
        if match is not None:
            claimed.add(match.id)

        out.append(
            Checkin(
                kind=kind,
                label=label,
                week=week,
                date=when,
                checkpoint_id=cp_id,
                target_weight_kg=planned,
                measured_weight_kg=_measured(when, today, trend_by_date, weights_by_date),
                entry_id=match.id if match else None,
                entry_date=match.date if match else None,
                photos=match.photos if match else 0,
                status=_status(when, today, match is not None),
                days_until=(when - today).days,
                period_weeks=max(0, week - previous_week),
            )
        )
        previous_week = week

    return out


def _nearest(
    entries: Sequence[EntryFacts], when: date, claimed: set[int]
) -> EntryFacts | None:
    candidates = [
        e
        for e in entries
        if e.id not in claimed
        and abs((e.date - when).days) <= CHECKIN_WINDOW_DAYS
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda e: (abs((e.date - when).days), e.date))


def _measured(
    when: date,
    today: date,
    trend_by_date: dict[date, float | None] | None,
    weights_by_date: dict[date, float] | None,
) -> float | None:
    """The weight to fill in for this anchor.

    The trend first, because a checkpoint is a statement about a body rather
    than about one morning's water. A raw weigh-in stands in when the trend is
    not defined yet, and a future anchor has no measurement at all.
    """
    if when > today:
        return None
    if trend_by_date is not None:
        trend = trend_by_date.get(when)
        if trend is not None:
            return trend
    if weights_by_date is not None:
        near = [
            (abs((d - when).days), d)
            for d in weights_by_date
            if abs((d - when).days) <= CHECKIN_WINDOW_DAYS
        ]
        if near:
            return weights_by_date[min(near)[1]]
    return None


def next_action(checkins: Sequence[Checkin]) -> Checkin | None:
    """The one the screen should shout about: the oldest thing still owed,
    otherwise whatever is due now, otherwise nothing.

    Overdue beats due deliberately. A missed checkpoint stays missed -- the
    photo of week 14 cannot be taken in week 20 -- so it keeps asking rather
    than being quietly superseded by the next one along.
    """
    overdue = [c for c in checkins if c.status == STATUS_OVERDUE]
    if overdue:
        return min(overdue, key=lambda c: c.date)
    due = [c for c in checkins if c.status == STATUS_DUE]
    if due:
        return min(due, key=lambda c: c.date)
    return None
