"""Encouraging metrics (BUILD_SPEC §3.6).

Framed around consistency and trend, never a single day's scale reading, and
never a red "off track". Bodyfat appears in none of these on purpose: it is a
low-confidence rough trend and must never be the basis of a win.

Pure functions over plain data; no database access.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta

#: Below this the week-over-week trend move is called "holding steady".
TREND_FLAT_BAND_KG = 0.15
#: Distance from the goal line still counted as "on pace".
PACE_TOLERANCE_KG = 0.5
#: A personal low must not be able to fire on day two.
MIN_TREND_DAYS_FOR_LOW = 14
#: Window for the "is the trend still pointed the right way" slope check.
SLOPE_WINDOW_DAYS = 28

DIRECTION_DOWN = "down"
DIRECTION_STEADY = "steady"
DIRECTION_UP = "up"

PACE_AHEAD = "ahead"
PACE_ON_PACE = "on_pace"
PACE_BEHIND = "behind"


@dataclass(frozen=True, slots=True)
class TrendDirection:
    band: str
    delta_kg: float | None
    text: str


@dataclass(frozen=True, slots=True)
class Pace:
    status: str
    delta_kg: float | None
    text: str


def logging_streak(
    calorie_dates: Iterable[date],
    today: date,
) -> int:
    """Consecutive days ending today where calories were logged.

    Keys on calories, not on row existence: once ingest is automated a row
    appears whether or not the user did anything, so row-existence would measure
    whether the phone had signal. Logging food is the part under their control.

    Today does not break the streak until it ends -- if today has no entry yet,
    the count runs back from yesterday.
    """
    logged = set(calorie_dates)
    cursor = today if today in logged else today - timedelta(days=1)
    streak = 0
    while cursor in logged:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def trend_direction(
    trend_now: float | None,
    trend_week_ago: float | None,
) -> TrendDirection:
    """Plain-language week-over-week move, from the trend and never a raw delta."""
    if trend_now is None or trend_week_ago is None:
        return TrendDirection(
            band=DIRECTION_STEADY, delta_kg=None, text="not enough data yet"
        )

    delta = trend_now - trend_week_ago
    if delta < -TREND_FLAT_BAND_KG:
        return TrendDirection(
            band=DIRECTION_DOWN,
            delta_kg=delta,
            text=f"down {abs(delta):.1f}kg this week",
        )
    if delta > TREND_FLAT_BAND_KG:
        return TrendDirection(
            band=DIRECTION_UP, delta_kg=delta, text=f"up {delta:.1f}kg this week"
        )
    return TrendDirection(
        band=DIRECTION_STEADY, delta_kg=delta, text="holding steady"
    )


def progress_toward_goal(
    start_weight_kg: float,
    target_weight_kg: float,
    trend_now: float | None,
) -> float | None:
    """Percent of the way from start to target, trend-based, clamped to 0-100."""
    span = start_weight_kg - target_weight_kg
    if trend_now is None or span == 0:
        return None
    return max(0.0, min(100.0, (start_weight_kg - trend_now) / span * 100.0))


def is_personal_best(
    trend_by_date: Mapping[date, float | None],
    today: date,
    *,
    losing: bool = True,
    min_days: int = MIN_TREND_DAYS_FOR_LOW,
) -> bool:
    """True when today's trend crosses beyond every prior day's trend.

    Trend, not raw. "Best" follows the goal's direction, so a gain goal gets a
    personal high rather than a low.
    """
    trend_now = trend_by_date.get(today)
    if trend_now is None:
        return False

    prior = [v for d, v in trend_by_date.items() if d < today and v is not None]
    if len(prior) < min_days:
        return False

    return trend_now < min(prior) if losing else trend_now > max(prior)


def pace_vs_plan(
    trend_now: float | None,
    goal_now: float | None,
    *,
    losing: bool = True,
    trend_slope_kg: float | None = None,
) -> Pace:
    """Trend against the goal line. Copy stays positive when behind."""
    if trend_now is None or goal_now is None:
        return Pace(
            status=PACE_ON_PACE, delta_kg=None, text="not enough data yet"
        )

    delta = trend_now - goal_now
    # Positive `signed` always means "further along than planned".
    signed = -delta if losing else delta

    if abs(delta) <= PACE_TOLERANCE_KG:
        return Pace(status=PACE_ON_PACE, delta_kg=delta, text="on pace")
    if signed > 0:
        return Pace(
            status=PACE_AHEAD,
            delta_kg=delta,
            text=f"{abs(delta):.1f}kg ahead of plan",
        )

    favourable = trend_slope_kg is not None and (
        trend_slope_kg < 0 if losing else trend_slope_kg > 0
    )
    return Pace(
        status=PACE_BEHIND,
        delta_kg=delta,
        text=(
            "trend's still pointed the right way"
            if favourable
            else "worth a look at the last few weeks"
        ),
    )


def trend_slope(
    trend_by_date: Mapping[date, float | None],
    today: date,
    *,
    window_days: int = SLOPE_WINDOW_DAYS,
) -> float | None:
    """Change in trend over the trailing window, in kg. Negative = falling."""
    now = trend_by_date.get(today)
    then = trend_by_date.get(today - timedelta(days=window_days))
    if now is None or then is None:
        return None
    return now - then


def consistency(logged_dates: Iterable[date], start_date: date, today: date) -> float | None:
    """Days with any log divided by days elapsed. A supporting figure, never the
    headline."""
    days_elapsed = (today - start_date).days + 1
    if days_elapsed <= 0:
        return None
    logged = sum(1 for d in set(logged_dates) if start_date <= d <= today)
    return min(1.0, logged / days_elapsed)


@dataclass(frozen=True, slots=True)
class Note:
    date: date
    text: str


def notes_timeline(entries: Iterable[tuple[date, str | None]]) -> list[Note]:
    """Non-empty progress-entry notes, most recent first, so "jeans fit looser"
    from six weeks ago resurfaces instead of staying buried."""
    notes = [
        Note(date=d, text=text.strip())
        for d, text in entries
        if text and text.strip()
    ]
    return sorted(notes, key=lambda n: n.date, reverse=True)
