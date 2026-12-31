"""Weekly bucketing and TDEE derivation (BUILD_SPEC §3.2 - §3.4).

The headline estimate is a span-based fit, not a chain of week-over-week
deltas. §3.3/§3.4 originally specified the latter, gated on weeks carrying five
days with both a weight and a calorie total; see the [CORRECTION] blocks there.
The short version: `n_complete` gated weight and calorie data together, but they
play different roles -- weigh-ins give the rate of change, food logs give
intake. A day with a weigh-in and no food log is perfectly good slope data, and
discarding it because the food log is missing threw away whole weeks for no
reason.

Pure functions over plain data; no database access.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from .healthexport import WARN_CALORIES_HIGH, WARN_CALORIES_LOW

DEFAULT_KCAL_PER_KG = 7700.0

#: Window length in weeks. Eight balances two errors that pull opposite ways:
#: a shorter window is noisier, a longer one lags, because TDEE genuinely falls
#: as you lose weight. Total error bottoms out around 8-12 weeks. The source
#: spreadsheet defaults to 12; its ancestor used 4.
DEFAULT_ROLLING_WEEKS = 8

#: Beyond a fortnight the linear kcal<->kg assumption stops being defensible.
MAX_INTERVAL_DAYS = 14

#: The seed, from the source spreadsheet: 13 kcal per lb of bodyweight.
SEED_KCAL_PER_KG = 13.0 * 2.20462
#: How wrong that heuristic can be. Individual TDEE at a given bodyweight varies
#: by roughly 15% with activity and lean mass, so the seed is worth about this
#: much and no more -- which is what lets measurement overtake it quickly.
SEED_PRIOR_SD = 400.0

#: Day-to-day scale noise, used until there are enough readings to measure the
#: user's own. A residual-based sigma needs at least three points; the estimate
#: has to be defined at two.
ASSUMED_WEIGHT_NOISE_KG = 0.5
#: Floor on measured noise. A scale reports in steps of 0.05-0.1kg, so residuals
#: below this are quantisation and rounding rather than evidence of precision.
#: Without the floor a near-perfectly-linear run drives the margin to ~0 and the
#: trust bar to full on a handful of readings.
MIN_WEIGHT_NOISE_KG = 0.1

#: Weigh-ins are not independent -- water retention persists for days -- so the
#: textbook standard error understates the true uncertainty. Measured from the
#: user's own residuals when there are enough, otherwise this.
DEFAULT_INFLATION = 1.5
MIN_RESIDUALS_FOR_RHO = 10
MIN_CONSECUTIVE_PAIRS = 6
MAX_RHO = 0.9

#: Trust runs 0 at this margin to 1 at that one. Anchors chosen to match the
#: convergence of real data, and corroborated by the source sheet's field
#: guidance: rough at two weeks, usable at a month, solid at two.
TRUST_FLOOR_MARGIN = 400.0
TRUST_CEIL_MARGIN = 75.0

#: The source spreadsheet rounds to 25; matching it keeps the number familiar,
#: and finer precision would be a fiction next to a margin in the hundreds.
DISPLAY_ROUNDING = 25.0

#: Calorie days outside this band are not counted: a 400 kcal day is a partial
#: log rather than a 400 kcal day. Biases the mean up for a genuine fast, which
#: is what the manual toggles are for.
INTAKE_MIN, INTAKE_MAX = WARN_CALORIES_LOW, WARN_CALORIES_HIGH

#: Counted, but worth a second look.
SUSPECT_CALORIES_LOW, SUSPECT_CALORIES_HIGH = 1200.0, 4500.0
SUSPECT_RESIDUAL_SIGMAS = 3.0

#: The suspicion mark hunts BAD DATA -- a different scale, clothes on, a
#: mistyped digit -- and nothing else. Real bodies move a surprising amount
#: overnight, so every threshold below is deliberately loose: a mark on an
#: ordinary water swing trains people to ignore the mark.
#:
#: Inside the settling fortnight there is no pace to compare against yet, so the
#: only bar is a flat one, and a high one. A kilo overnight at the start of a
#: diet is the glycogen going; that is the window doing its job, not an error.
SETTLING_JUMP_KG_PER_DAY = 1.5

#: Afterwards the weight has consolidated and the user's own measured pace says
#: what to expect. On top of it sits an allowance for water, which is what makes
#: a 1kg move ordinary and a 2kg one odd.
WATER_ALLOWANCE_KG = 1.5
#: Water wanders rather than accumulating, so the allowance grows with the root
#: of the gap: two weigh-ins three days apart tolerate ~2.6kg, not 4.5kg.
#: Beyond this many days apart the comparison says nothing worth marking.
MAX_SUSPECT_GAP_DAYS = 10

#: A residual has to clear the sigma test AND this, so a tight run of readings
#: cannot drive 3-sigma down to a few hundred grams and start marking wobble.
RESIDUAL_FLOOR_KG = 2.0

NOTE_SETTLING_WATER = "likely water, not fat"
NOTE_BEYOND_PACE = "bigger than your pace explains"
NOTE_OFF_TREND = "far off your trend"
NOTE_SWITCHED_OFF = "switched off"

#: A drastic diet change sheds water in the first days, and read as fat that
#: implies an enormous TDEE. This is the single most-reported failure of the
#: source spreadsheet, whose users all fixed it by deleting their opening week.
#: Flagged and surfaced, never auto-excluded.
WATER_WINDOW_DAYS = 14

#: Below this many readings the opening fortnight's average is not worth
#: proposing as a start weight -- two weigh-ins taken on a swing ARE the swing.
MIN_OPENING_WEIGH_INS = 4
#: Under this the typed start weight and the fortnight's average are telling the
#: same story, and offering to swap one for the other is just noise.
OPENING_SUGGESTION_MIN_DIFF_KG = 0.2

CONFIDENCE_GOOD = "good"
CONFIDENCE_FAIR = "fair"
CONFIDENCE_LOW = "low"

STATE_COUNTED = "counted"
STATE_SUSPECT = "suspect"
STATE_EXCLUDED_AUTO = "excluded_auto"
STATE_EXCLUDED_MANUAL = "excluded_manual"

REASON_NO_WEIGH_INS = "no_weigh_ins"
REASON_NO_INTAKE = "no_intake"
REASON_SINGLE_DAY = "single_day"


@dataclass(frozen=True, slots=True)
class DailyRecord:
    date: date
    weight_kg: float | None = None
    calories: float | None = None
    #: User state, never written by ingest -- a re-push must not resurrect a day
    #: that was deliberately switched off.
    weight_excluded: bool = False
    calories_excluded: bool = False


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


@dataclass(frozen=True, slots=True)
class WeeklyTdee:
    bucket: WeeklyBucket
    tdee: float | None
    interval_days: int | None

    @property
    def confidence(self) -> str:
        return self.bucket.confidence


def _confidence(n_complete: int) -> str:
    """Describes how well a week was logged. Descriptive only -- it gates
    nothing. It used to decide whether a week counted at all, which is the
    behaviour the [CORRECTION] in §3.4 retires."""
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
        # A value switched off by hand is not a measurement here either, or the
        # weekly table would argue with the estimate above it.
        weight_days = [
            r for r in rows if r.weight_kg is not None and not r.weight_excluded
        ]
        calorie_days = [
            r for r in rows if r.calories is not None and not r.calories_excluded
        ]
        logged = {r.date for r in calorie_days}
        n_complete = sum(1 for r in weight_days if r.date in logged)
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
    """One entry per bucket, each paired with the previous one that has a
    midpoint.

    No bucket is skipped for being thinly logged. These per-week figures are
    diagnostic -- the "why" behind the weekly table -- and are never the
    headline; the source spreadsheet's author is emphatic that weekly numbers
    bounce around too much to act on, and the span-based estimate is what the
    screen leads with.
    """
    out: list[WeeklyTdee] = []
    previous: WeeklyBucket | None = None
    for bucket in buckets:
        if bucket.midpoint_date is None:
            out.append(WeeklyTdee(bucket=bucket, tdee=None, interval_days=None))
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


def theil_sen(points: Sequence[tuple[int, float]]) -> tuple[float, float] | None:
    """Median of pairwise slopes, plus the matching intercept.

    Robust where least squares is not: a single bad reading -- a different
    scale, clothes on, a mistyped digit -- has enormous leverage in a
    least-squares fit and can move TDEE by hundreds of kcal, while the median of
    pairwise slopes barely notices it. At two points it is exactly least
    squares, so nothing is lost early.
    """
    if len(points) < 2:
        return None
    slopes = [
        (yj - yi) / (xj - xi)
        for i, (xi, yi) in enumerate(points)
        for xj, yj in points[i + 1 :]
        if xj != xi
    ]
    if not slopes:
        return None
    slope = statistics.median(slopes)
    return slope, statistics.median(y - slope * x for x, y in points)


def robust_sigma(residuals: Sequence[float]) -> float:
    """Scale from the median absolute deviation.

    Consistent with the robust slope: an outlier that does not move the fit
    should not widen the margin either. Falls back to the assumed scale noise
    when there are too few points to measure -- with two points the line passes
    through both and every residual is zero, which is not evidence of precision.
    """
    if len(residuals) < 3:
        return ASSUMED_WEIGHT_NOISE_KG
    centre = statistics.median(residuals)
    mad = statistics.median([abs(r - centre) for r in residuals])
    sigma = mad * 1.4826
    if sigma <= 0:
        return ASSUMED_WEIGHT_NOISE_KG
    return max(sigma, MIN_WEIGHT_NOISE_KG)


def lag1_autocorrelation(residuals: Mapping[date, float]) -> float | None:
    """Correlation between residuals one day apart.

    Only consecutive-day pairs count: the series is irregular, and treating a
    gap of five days as a lag-1 step would measure nothing.
    """
    pairs = [
        (r, residuals[d + timedelta(days=1)])
        for d, r in residuals.items()
        if d + timedelta(days=1) in residuals
    ]
    if len(residuals) < MIN_RESIDUALS_FOR_RHO or len(pairs) < MIN_CONSECUTIVE_PAIRS:
        return None
    first = [a for a, _ in pairs]
    second = [b for _, b in pairs]
    try:
        return statistics.correlation(first, second)
    except statistics.StatisticsError:
        return None


def inflation_factor(rho: float | None) -> float:
    """Variance inflation for serially correlated readings.

    Water retention persists for days, so weigh-ins are not the independent
    draws the textbook standard error assumes. Without this the margin reads
    too tight and the trust bar fills roughly a week early.
    """
    if rho is None:
        return DEFAULT_INFLATION
    rho = max(0.0, min(MAX_RHO, rho))
    return ((1.0 + rho) / (1.0 - rho)) ** 0.5


def complete_intake_days(
    records: Iterable[DailyRecord], today: date
) -> list[DailyRecord]:
    """Days whose calorie total is finished, plausible and not switched off.

    Today is never complete -- it is still being eaten -- and a total below the
    plausible floor is a partial log rather than a genuinely tiny day.
    """
    return [
        r
        for r in records
        if r.calories is not None
        and not r.calories_excluded
        and r.date < today
        and INTAKE_MIN <= r.calories <= INTAKE_MAX
    ]


def _round_display(value: float) -> float:
    return round(value / DISPLAY_ROUNDING) * DISPLAY_ROUNDING


def trust_from_margin(margin: float | None) -> float:
    """0 when the margin is useless, 1 when it is tight, log-spaced between."""
    if margin is None or margin <= 0:
        return 0.0
    if margin >= TRUST_FLOOR_MARGIN:
        return 0.0
    if margin <= TRUST_CEIL_MARGIN:
        return 1.0
    span = math.log(TRUST_FLOOR_MARGIN) - math.log(TRUST_CEIL_MARGIN)
    return (math.log(TRUST_FLOOR_MARGIN) - math.log(margin)) / span


@dataclass(frozen=True, slots=True)
class TdeeEstimate:
    #: What the screen shows: the seed and the measurement, weighted by how much
    #: each is worth. Rounded; `margin` is the standard deviation of that blend.
    value: float | None
    margin: float | None
    trust: float
    #: The measurement on its own, unblended. Shown as a secondary line so the
    #: blend never hides what the data actually says.
    measured_value: float | None
    measured_margin: float | None
    seed_value: float | None
    mean_calories: float | None
    slope_kg_per_day: float | None
    intake_days: int
    weigh_ins: int
    span_days: int
    reason: str | None = None


def estimate_tdee(
    records: Sequence[DailyRecord],
    today: date,
    *,
    kcal_per_kg: float = DEFAULT_KCAL_PER_KG,
    window_days: int = DEFAULT_ROLLING_WEEKS * 7,
    seed_weight_kg: float | None = None,
) -> TdeeEstimate:
    """TDEE over a trailing window: intake, less what the weight trend implies.

        TDEE = mean_intake - slope_kg_per_day * kcal_per_kg

    Same physics as the source spreadsheet, but fitted across every weigh-in in
    the window instead of differencing two weekly averages -- and with nothing
    imputed. The spreadsheet fills missing days by carrying the last reading
    forward, so one weigh-in becomes seven identical readings wearing the
    precision of seven measurements. Here a gap is simply a gap, and the margin
    reflects it.

    Sign check, do not "simplify" this away: losing weight makes the slope
    negative, so subtracting it raises TDEE above intake. That is correct.
    """
    window_start = today - timedelta(days=window_days)
    in_window = [r for r in records if window_start <= r.date <= today]

    weigh_ins = [
        (r.date.toordinal(), r.weight_kg)
        for r in in_window
        if r.weight_kg is not None and not r.weight_excluded
    ]
    intake = complete_intake_days(in_window, today)

    seed = seed_weight_kg * SEED_KCAL_PER_KG if seed_weight_kg else None
    span = (
        max(d for d, _ in weigh_ins) - min(d for d, _ in weigh_ins) + 1
        if weigh_ins
        else 0
    )

    def bare(reason: str) -> TdeeEstimate:
        """No measurement yet -- the seed stands alone, at its own precision."""
        return TdeeEstimate(
            value=_round_display(seed) if seed is not None else None,
            margin=SEED_PRIOR_SD if seed is not None else None,
            trust=trust_from_margin(SEED_PRIOR_SD) if seed is not None else 0.0,
            measured_value=None,
            measured_margin=None,
            seed_value=seed,
            mean_calories=(
                statistics.fmean([r.calories for r in intake]) if intake else None
            ),
            slope_kg_per_day=None,
            intake_days=len(intake),
            weigh_ins=len(weigh_ins),
            span_days=span,
            reason=reason,
        )

    if len(weigh_ins) < 2:
        return bare(REASON_NO_WEIGH_INS)
    if not intake:
        return bare(REASON_NO_INTAKE)

    fit = theil_sen(sorted(weigh_ins))
    if fit is None:
        return bare(REASON_SINGLE_DAY)
    slope, intercept = fit

    xs = [x for x, _ in weigh_ins]
    mean_x = statistics.fmean(xs)
    sxx = sum((x - mean_x) ** 2 for x in xs)
    if sxx <= 0:
        return bare(REASON_SINGLE_DAY)

    by_date = {
        date.fromordinal(x): y - (slope * x + intercept) for x, y in weigh_ins
    }
    sigma = robust_sigma(list(by_date.values()))
    inflation = inflation_factor(lag1_autocorrelation(by_date))

    calories = [r.calories for r in intake]
    mean_calories = statistics.fmean(calories)
    se_intake = (
        statistics.stdev(calories) / len(calories) ** 0.5 if len(calories) > 1 else 0.0
    )

    measured = mean_calories - slope * kcal_per_kg
    se_slope_kcal = (sigma / sxx**0.5) * kcal_per_kg
    measured_margin = ((se_slope_kcal**2 + se_intake**2) ** 0.5) * inflation

    if seed is None:
        value, margin = measured, measured_margin
    else:
        # Precision weighting: each estimate counts for as much as it is worth.
        # Early on the measurement is nearly worthless and the seed carries the
        # number; within weeks that reverses without a discontinuity anywhere.
        w_seed = 1.0 / SEED_PRIOR_SD**2
        w_meas = 1.0 / measured_margin**2 if measured_margin > 0 else float("inf")
        value = (seed * w_seed + measured * w_meas) / (w_seed + w_meas)
        margin = (1.0 / (w_seed + w_meas)) ** 0.5

    return TdeeEstimate(
        value=_round_display(value),
        margin=margin,
        trust=trust_from_margin(margin),
        measured_value=_round_display(measured),
        measured_margin=measured_margin,
        seed_value=seed,
        mean_calories=mean_calories,
        slope_kg_per_day=slope,
        intake_days=len(intake),
        weigh_ins=len(weigh_ins),
        span_days=span,
    )


@dataclass(frozen=True, slots=True)
class CellStates:
    """What the Data tab shows per day, and why."""

    date: date
    weight_state: str
    calories_state: str
    weight_note: str | None = None
    calories_note: str | None = None


def settling_anchor(
    records: Sequence[DailyRecord], goal_start: date | None
) -> date | None:
    """Day 1 of the settling fortnight.

    The water drop follows the diet change, which is when logging starts -- not
    the date written on the goal. Those routinely differ: a goal set to begin
    next Monday does not stop the scale moving this week. Whichever came first
    wins, and every consumer of the window has to agree on this or the Data tab
    ends up explaining a fortnight the marks were not read from.
    """
    first_logged = min((r.date for r in records), default=None)
    if goal_start is None:
        return first_logged
    if first_logged is None:
        return goal_start
    return min(goal_start, first_logged)


def classify_cells(
    records: Sequence[DailyRecord],
    today: date,
    *,
    goal_start: date | None = None,
) -> list[CellStates]:
    """Sort every value into counted / suspect / excluded, with a reason.

    "Suspect" still counts. It marks the values worth a human glance, which is
    the point of having toggles at all -- the app says where to look and the
    person decides, rather than silently dropping data on a heuristic.
    """
    ordered = sorted(records, key=lambda r: r.date)
    weigh_ins = [
        (r.date.toordinal(), r.weight_kg)
        for r in ordered
        if r.weight_kg is not None and not r.weight_excluded
    ]

    residuals: dict[date, float] = {}
    sigma = ASSUMED_WEIGHT_NOISE_KG
    fit = theil_sen(weigh_ins) if len(weigh_ins) >= 2 else None
    if fit is not None:
        slope, intercept = fit
        residuals = {
            date.fromordinal(x): y - (slope * x + intercept) for x, y in weigh_ins
        }
        sigma = robust_sigma(list(residuals.values()))

    anchor = settling_anchor(ordered, goal_start)
    pace = settled_pace_kg_per_day(ordered, anchor)

    previous: DailyRecord | None = None
    out: list[CellStates] = []
    for r in ordered:
        weight_state, weight_note = _classify_weight(
            r, previous, residuals, sigma, anchor, pace
        )
        calories_state, calories_note = _classify_calories(r, today)
        out.append(
            CellStates(
                date=r.date,
                weight_state=weight_state,
                calories_state=calories_state,
                weight_note=weight_note,
                calories_note=calories_note,
            )
        )
        # A reading switched off is not something to compare the next one with:
        # after a typo is excluded, the ordinary day behind it must lose its mark.
        if r.weight_kg is not None and not r.weight_excluded:
            previous = r
    return out


def settled_pace_kg_per_day(
    records: Sequence[DailyRecord], anchor: date | None
) -> float | None:
    """The user's own rate of change, measured after the weight consolidated.

    Deliberately the MEASURED pace, not the plan's: the question a suspicion
    mark answers is "could this body have done that", and only the body's own
    history knows. Returns None until there are two weigh-ins past the settling
    fortnight, which is what makes the flat settling rule the whole story early
    on rather than a special case bolted onto a pace that does not exist.
    """
    if anchor is None:
        return None
    settled_from = anchor + timedelta(days=WATER_WINDOW_DAYS)
    points = [
        (r.date.toordinal(), r.weight_kg)
        for r in records
        if r.weight_kg is not None and not r.weight_excluded and r.date >= settled_from
    ]
    fit = theil_sen(sorted(points)) if len(points) >= 2 else None
    return fit[0] if fit is not None else None


def suspect_move_kg(days: int, pace_kg_per_day: float | None) -> float:
    """How much movement over `days` is unremarkable.

    Two parts, and they answer different questions. What the body is doing --
    the measured pace, which scales with elapsed days. And what water is doing
    on top of it -- an allowance that grows with the ROOT of the gap, because
    water wanders back and forth rather than accumulating. Overnight that comes
    to roughly 1.5kg, which is the line the product wants: a kilo is a sharp but
    ordinary swing, two kilos is a different scale or a typo.
    """
    expected = abs(pace_kg_per_day or 0.0) * days
    return expected + WATER_ALLOWANCE_KG * (days**0.5)


def _classify_weight(
    record: DailyRecord,
    previous: DailyRecord | None,
    residuals: Mapping[date, float],
    sigma: float,
    anchor: date | None,
    pace_kg_per_day: float | None,
) -> tuple[str, str | None]:
    if record.weight_kg is None:
        return STATE_EXCLUDED_AUTO, None
    if record.weight_excluded:
        return STATE_EXCLUDED_MANUAL, NOTE_SWITCHED_OFF

    settling = anchor is not None and (
        anchor <= record.date < anchor + timedelta(days=WATER_WINDOW_DAYS)
    )

    if previous is not None and previous.weight_kg is not None:
        days = (record.date - previous.date).days
        move = abs(record.weight_kg - previous.weight_kg)
        if 0 < days <= MAX_SUSPECT_GAP_DAYS:
            if settling:
                # No pace exists yet, so the only bar is a flat, high one. A
                # fast drop here is the glycogen going, which is what the
                # opening fortnight IS -- worth knowing about for the TDEE
                # estimate, never worth calling an error.
                if move > SETTLING_JUMP_KG_PER_DAY * days:
                    return STATE_SUSPECT, NOTE_SETTLING_WATER
            elif move > suspect_move_kg(days, pace_kg_per_day):
                return STATE_SUSPECT, NOTE_BEYOND_PACE

    residual = residuals.get(record.date)
    if residual is not None and abs(residual) > max(
        SUSPECT_RESIDUAL_SIGMAS * sigma, RESIDUAL_FLOOR_KG
    ):
        return STATE_SUSPECT, NOTE_OFF_TREND

    return STATE_COUNTED, None


@dataclass(frozen=True, slots=True)
class OpeningWindow:
    """The opening fortnight, described rather than judged.

    Two things live here. The first is disclosure: inside the window the bar for
    a mark is a flat 1.5kg a day, because there is no measured pace yet to
    compare against and an early kilo is the glycogen going. Without the
    window's bounds and its spread on screen, a mark in here reads as the app
    picking days at random.

    The second is the repair. A start weight is typed from memory or from one
    morning's reading, and one morning inside a settling fortnight is as likely
    to be the peak as the floor -- so the fortnight's own average is the better
    anchor for the plan, whichever way it moves it.
    """

    start: date
    end: date
    weigh_ins: int
    mean_weight_kg: float | None
    min_weight_kg: float | None
    max_weight_kg: float | None
    stated_start_kg: float | None
    #: Only set when it is worth acting on: enough readings, and far enough from
    #: what was typed to be a different plan.
    suggested_start_kg: float | None
    #: False while the fortnight is still running -- the average will move.
    complete: bool


def opening_window(
    records: Sequence[DailyRecord],
    today: date,
    *,
    goal_start: date | None,
    stated_start_kg: float | None = None,
) -> OpeningWindow | None:
    """What the first `WATER_WINDOW_DAYS` of the goal actually weighed.

    Reads every weigh-in in the window that has not been switched off by hand:
    a day the user excluded is a day they have already ruled on, and folding it
    back into the suggested start weight would argue with them.
    """
    if goal_start is None:
        return None

    # The same anchor `classify_cells` marked from, or this would describe a
    # fortnight the marks on screen were never read from.
    start = settling_anchor(records, goal_start)
    if start is None:
        return None
    end = start + timedelta(days=WATER_WINDOW_DAYS - 1)
    weights = [
        r.weight_kg
        for r in records
        if r.weight_kg is not None
        and not r.weight_excluded
        and start <= r.date <= end
    ]

    mean = statistics.fmean(weights) if weights else None
    suggested = None
    if (
        mean is not None
        and len(weights) >= MIN_OPENING_WEIGH_INS
        and stated_start_kg is not None
        and abs(round(mean, 1) - stated_start_kg) >= OPENING_SUGGESTION_MIN_DIFF_KG
    ):
        suggested = round(mean, 1)

    return OpeningWindow(
        start=start,
        end=end,
        weigh_ins=len(weights),
        mean_weight_kg=mean,
        min_weight_kg=min(weights) if weights else None,
        max_weight_kg=max(weights) if weights else None,
        stated_start_kg=stated_start_kg,
        suggested_start_kg=suggested,
        complete=today > end,
    )


def _classify_calories(record: DailyRecord, today: date) -> tuple[str, str | None]:
    if record.calories is None:
        return STATE_EXCLUDED_AUTO, None
    if record.calories_excluded:
        return STATE_EXCLUDED_MANUAL, "switched off"
    if record.date >= today:
        return STATE_EXCLUDED_AUTO, "today is not finished"
    if not INTAKE_MIN <= record.calories <= INTAKE_MAX:
        return STATE_EXCLUDED_AUTO, "outside a plausible day"
    if record.calories < SUSPECT_CALORIES_LOW:
        return STATE_SUSPECT, "low — a part-logged day?"
    if record.calories > SUSPECT_CALORIES_HIGH:
        return STATE_SUSPECT, "unusually high"
    return STATE_COUNTED, None


@dataclass(frozen=True, slots=True)
class HistoryPoint:
    date: date
    value: float | None
    margin: float | None
    trust: float


def estimate_history(
    records: Sequence[DailyRecord],
    today: date,
    *,
    kcal_per_kg: float = DEFAULT_KCAL_PER_KG,
    window_days: int = DEFAULT_ROLLING_WEEKS * 7,
    seed_weight_kg: float | None = None,
    step_days: int = 7,
) -> list[HistoryPoint]:
    """The estimate as it would have read on each earlier day.

    This is the convergence curve -- the whole point of showing a number from
    the first pair rather than withholding one. Each step sees only the data
    that existed by then, so the line is what you would actually have watched.
    """
    if not records:
        return []

    first = min(r.date for r in records)
    out: list[HistoryPoint] = []
    cursor = first
    while cursor < today:
        out.append(_history_point(records, cursor, kcal_per_kg, window_days, seed_weight_kg))
        cursor += timedelta(days=step_days)
    out.append(_history_point(records, today, kcal_per_kg, window_days, seed_weight_kg))
    return out


def _history_point(
    records: Sequence[DailyRecord],
    as_of: date,
    kcal_per_kg: float,
    window_days: int,
    seed_weight_kg: float | None,
) -> HistoryPoint:
    known = [r for r in records if r.date <= as_of]
    # The seed too: today's weight was not known then, and early on the seed is
    # most of the number.
    weighed = [
        r for r in known if r.weight_kg is not None and not r.weight_excluded
    ]
    if weighed:
        seed_weight_kg = max(weighed, key=lambda r: r.date).weight_kg
    estimate = estimate_tdee(
        known,
        as_of,
        kcal_per_kg=kcal_per_kg,
        window_days=window_days,
        seed_weight_kg=seed_weight_kg,
    )
    return HistoryPoint(
        date=as_of,
        value=estimate.value,
        margin=estimate.margin,
        trust=estimate.trust,
    )
