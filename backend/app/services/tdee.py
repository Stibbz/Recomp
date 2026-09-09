"""Weekly bucketing and TDEE derivation (BUILD_SPEC §3.2 - §3.4).

Pure functions over plain data; no database access.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

DEFAULT_KCAL_PER_KG = 7700.0
DEFAULT_ROLLING_WEEKS = 6

#: Beyond a fortnight the linear kcal<->kg assumption stops being defensible.
MAX_INTERVAL_DAYS = 14

CONFIDENCE_GOOD = "good"
CONFIDENCE_FAIR = "fair"
CONFIDENCE_LOW = "low"

#: 'low' weeks are excluded from every TDEE computation.
USABLE_CONFIDENCES = (CONFIDENCE_GOOD, CONFIDENCE_FAIR)


@dataclass(frozen=True, slots=True)
class DailyRecord:
    date: date
    weight_kg: float | None = None
    calories: float | None = None


@dataclass(frozen=True, slots=True)
class WeeklyBucket:
    iso_year: int
    iso_week: int
    days_with_weight: int
    days_with_calories: int
    n_complete: int
    avg_weight_kg: float | None
    avg_calories: float | None
    midpoint_date: date | None
    confidence: str

    @property
    def key(self) -> tuple[int, int]:
        return (self.iso_year, self.iso_week)

    @property
    def usable(self) -> bool:
        return self.confidence in USABLE_CONFIDENCES


@dataclass(frozen=True, slots=True)
class WeeklyTdee:
    bucket: WeeklyBucket
    tdee: float | None
    interval_days: int | None

    @property
    def confidence(self) -> str:
        return self.bucket.confidence


@dataclass(frozen=True, slots=True)
class HeadlineTdee:
    value: float | None
    reason: str | None = None
    have: int = 0
    need: int = 0


def _confidence(n_complete: int) -> str:
    if n_complete >= 5:
        return CONFIDENCE_GOOD
    if n_complete == 4:
        return CONFIDENCE_FAIR
    return CONFIDENCE_LOW


def _mean_date(days: Sequence[date]) -> date:
    """Mean of the contributing dates.

    Not the Monday of the week: a week weighed only Fri/Sat/Sun is centred on
    Saturday, and pretending it sits on Wednesday puts a systematic error into
    every delta computed from it.
    """
    return date.fromordinal(round(sum(d.toordinal() for d in days) / len(days)))


def bucket_daily_logs(records: Iterable[DailyRecord]) -> list[WeeklyBucket]:
    """Group daily logs into ISO weeks, sorted by (iso_year, iso_week).

    Bucketing by `date.year` splits ISO week 53 across a year boundary and sorts
    December after January; `isocalendar()[0]` is the only correct key here.
    """
    grouped: dict[tuple[int, int], list[DailyRecord]] = {}
    for rec in records:
        iso_year, iso_week, _ = rec.date.isocalendar()
        grouped.setdefault((iso_year, iso_week), []).append(rec)

    buckets: list[WeeklyBucket] = []
    for (iso_year, iso_week), rows in sorted(grouped.items()):
        weight_days = [r for r in rows if r.weight_kg is not None]
        calorie_days = [r for r in rows if r.calories is not None]
        n_complete = sum(
            1 for r in rows if r.weight_kg is not None and r.calories is not None
        )
        buckets.append(
            WeeklyBucket(
                iso_year=iso_year,
                iso_week=iso_week,
                days_with_weight=len(weight_days),
                days_with_calories=len(calorie_days),
                n_complete=n_complete,
                avg_weight_kg=(
                    sum(r.weight_kg for r in weight_days) / len(weight_days)
                    if weight_days
                    else None
                ),
                avg_calories=(
                    sum(r.calories for r in calorie_days) / len(calorie_days)
                    if calorie_days
                    else None
                ),
                midpoint_date=(
                    _mean_date([r.date for r in weight_days]) if weight_days else None
                ),
                confidence=_confidence(n_complete),
            )
        )
    return buckets


def weekly_tdee(
    current: WeeklyBucket,
    previous: WeeklyBucket,
    kcal_per_kg: float = DEFAULT_KCAL_PER_KG,
) -> float | None:
    """TDEE for `current`, measured against the previous usable bucket.

    Divides by the ACTUAL elapsed days between midpoints, not a hardcoded 7:
    `previous` may be several weeks back if intervening weeks were excluded, and
    uneven sampling shifts the midpoints even for adjacent weeks.

    Sign check, do not "simplify" this away: losing weight makes `delta_kg`
    negative, so subtracting it raises TDEE above intake. That is correct.
    """
    if None in (
        current.midpoint_date,
        previous.midpoint_date,
        current.avg_weight_kg,
        previous.avg_weight_kg,
        current.avg_calories,
    ):
        return None

    days = (current.midpoint_date - previous.midpoint_date).days
    if days <= 0 or days > MAX_INTERVAL_DAYS:
        return None

    delta_kg = current.avg_weight_kg - previous.avg_weight_kg
    return current.avg_calories - (delta_kg * kcal_per_kg / days)


def weekly_tdee_series(
    buckets: Sequence[WeeklyBucket],
    kcal_per_kg: float = DEFAULT_KCAL_PER_KG,
) -> list[WeeklyTdee]:
    """One entry per usable bucket, each paired with the previous usable one."""
    out: list[WeeklyTdee] = []
    previous: WeeklyBucket | None = None
    for bucket in buckets:
        if not bucket.usable:
            continue
        if previous is None:
            out.append(WeeklyTdee(bucket=bucket, tdee=None, interval_days=None))
        else:
            interval = (
                (bucket.midpoint_date - previous.midpoint_date).days
                if bucket.midpoint_date and previous.midpoint_date
                else None
            )
            out.append(
                WeeklyTdee(
                    bucket=bucket,
                    tdee=weekly_tdee(bucket, previous, kcal_per_kg),
                    interval_days=interval,
                )
            )
        previous = bucket
    return out


def headline_tdee(
    weekly: Sequence[WeeklyTdee],
    rolling_weeks: int = DEFAULT_ROLLING_WEEKS,
) -> HeadlineTdee:
    """Rolling mean over the last `rolling_weeks` GOOD weeks.

    Gates on the count of good weeks, not on calendar age: ten calendar weeks
    containing three good ones would pass an age check and present an average of
    three noisy points as though it were reliable.
    """
    good = [
        w
        for w in weekly
        if w.bucket.confidence == CONFIDENCE_GOOD and w.tdee is not None
    ]
    if len(good) < rolling_weeks:
        return HeadlineTdee(
            value=None,
            reason="insufficient_data",
            have=len(good),
            need=rolling_weeks,
        )
    window = good[-rolling_weeks:]
    return HeadlineTdee(
        value=sum(w.tdee for w in window) / len(window),
        have=len(good),
        need=rolling_weeks,
    )
