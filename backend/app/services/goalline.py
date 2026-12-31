"""Goal line: piecewise geometric interpolation through checkpoints (§3.5).

The weekly rate is an OUTPUT of the user's own checkpoints, never a stored
constant. Nothing here is persisted -- it is a few dozen float operations,
computed on read.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

DAYS_PER_WEEK = 7


@dataclass(frozen=True, slots=True)
class Anchor:
    week: int
    weight_kg: float


@dataclass(frozen=True, slots=True)
class Segment:
    start_week: int
    end_week: int
    start_weight_kg: float
    end_weight_kg: float
    weekly_rate: float  # fractional, e.g. -0.0043 for -0.43%/week


def week_of(day: date, start_date: date) -> int:
    """0-indexed; week 0 is the first week of the goal. Negative before start."""
    delta = (day - start_date).days
    return delta // DAYS_PER_WEEK if delta >= 0 else -((-delta + 6) // DAYS_PER_WEEK)


def build_anchors(
    *,
    start_weight_kg: float,
    start_date: date,
    target_weight_kg: float,
    target_date: date,
    checkpoints: Iterable[tuple[int, float | None]] = (),
) -> list[Anchor]:
    """Sorted anchors: week 0, then each checkpoint carrying a target weight,
    then the goal target -- appended only if no checkpoint already sits there.

    A checkpoint past the target is ignored. Shortening a goal leaves one behind,
    and the line would otherwise run on past the end and back up to it.
    """
    final_week = week_of(target_date, start_date)
    by_week: dict[int, float] = {0: start_weight_kg}
    for week, weight in checkpoints:
        if weight is not None and 0 < week <= final_week:
            by_week[week] = weight

    if final_week > 0 and final_week not in by_week:
        by_week[final_week] = target_weight_kg

    return [Anchor(week=w, weight_kg=by_week[w]) for w in sorted(by_week)]


def segments(anchors: Sequence[Anchor]) -> list[Segment]:
    """Implied geometric rate between each consecutive pair of anchors."""
    out: list[Segment] = []
    for a, b in zip(anchors, anchors[1:]):
        span = b.week - a.week
        if span <= 0 or a.weight_kg <= 0 or b.weight_kg <= 0:
            continue
        rate = (b.weight_kg / a.weight_kg) ** (1.0 / span) - 1.0
        out.append(
            Segment(
                start_week=a.week,
                end_week=b.week,
                start_weight_kg=a.weight_kg,
                end_weight_kg=b.weight_kg,
                weekly_rate=rate,
            )
        )
    return out


def goal_weight_at(anchors: Sequence[Anchor], week: float) -> float | None:
    """Target weight at a (possibly fractional) week.

    Before week 0 the line does not exist. Past the final anchor it is flat --
    that is maintenance, not continued loss.
    """
    if not anchors or week < anchors[0].week:
        return None
    if week >= anchors[-1].week:
        return anchors[-1].weight_kg

    for seg in segments(anchors):
        if seg.start_week <= week <= seg.end_week:
            return seg.start_weight_kg * (1.0 + seg.weekly_rate) ** (
                week - seg.start_week
            )
    return None


def goal_series(
    anchors: Sequence[Anchor], start_date: date, days: Iterable[date]
) -> list[tuple[date, float | None]]:
    """Goal weight per calendar day, aligned to the trend's date axis.

    Fractional weeks are used deliberately: a per-week step function would draw
    a staircase against a smooth trend line.
    """
    return [
        (d, goal_weight_at(anchors, (d - start_date).days / DAYS_PER_WEEK))
        for d in days
    ]
