"""Weight trend (BUILD_SPEC §3.1).

Daily scale weight is noise. Everything user-facing reads the trend, never a
single reading. Pure functions over plain data; no database access.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta

TREND_WINDOW_DAYS = 7
MIN_READINGS_IN_WINDOW = 3


@dataclass(frozen=True, slots=True)
class TrendPoint:
    date: date
    raw: float | None
    trend: float | None


def weights_by_date(rows: Iterable[tuple[date, float | None]]) -> dict[date, float]:
    """Drop null weights and collapse to a date -> kg mapping."""
    return {d: w for d, w in rows if w is not None}


def trend_at(
    day: date,
    weights: Mapping[date, float],
    *,
    window_days: int = TREND_WINDOW_DAYS,
    min_readings: int = MIN_READINGS_IN_WINDOW,
) -> float | None:
    """Trailing simple mean over [day - (window-1), day].

    Returns None when the window holds fewer than `min_readings` values, so the
    chart breaks the line rather than interpolating across a gap.
    """
    first = day - timedelta(days=window_days - 1)
    # Looked up by day rather than by scanning every reading: this runs once per
    # day drawn, and a scan makes that quadratic in the length of the history.
    window = (first + timedelta(days=i) for i in range(window_days))
    values = [weights[d] for d in window if d in weights]
    if len(values) < min_readings:
        return None
    return sum(values) / len(values)


def trend_series(
    weights: Mapping[date, float],
    start: date,
    end: date,
    *,
    window_days: int = TREND_WINDOW_DAYS,
    min_readings: int = MIN_READINGS_IN_WINDOW,
) -> list[TrendPoint]:
    """One point per calendar day in [start, end], gaps included."""
    if end < start:
        return []
    points: list[TrendPoint] = []
    day = start
    while day <= end:
        points.append(
            TrendPoint(
                date=day,
                raw=weights.get(day),
                trend=trend_at(
                    day, weights, window_days=window_days, min_readings=min_readings
                ),
            )
        )
        day += timedelta(days=1)
    return points
