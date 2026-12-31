"""Ingest payload parser (BUILD_SPEC §5.1, §5.3).

The payload contract is ours, not a vendor's -- the phones post from an iOS
Shortcut, so this parses a shape we defined rather than one we discovered:

    {"date": "2026-09-14", "weight": 93.8, "energy": 8912, "energy_unit": "kJ"}

A body may be one such object, a bare array of them, or {"days": [...]}.
Aliases are accepted because a Shortcut's JSON is hand-assembled on a phone and
`weight_kg` / `calories` are the obvious things to type.

Three shapes parse. The metric-named one is what the phone uses now:

    {"metric": "carbohydrates", "unit": "g", "values": [...], "dates": [...]}

Its field names do not change with the metric, so one Shortcut body serves all
of them -- see METRICS. `weight_values` / `energy_values` (parse_samples) and
the per-day objects above still parse, for the curl tests and the backfill.

Pure functions over plain data; no database access.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

#: A weigh-in before this local hour belongs to the previous day: a 01:00
#: reading is the end of the night before, not the start of the morning.
DAY_ROLLOVER_HOUR = 4

#: Read the unit, never assume it. Dutch Health installations frequently report
#: dietary energy in kJ; taken as kcal that is a 4.184x error which produces a
#: plausible-looking TDEE around 8000 that nothing else would catch.
ENERGY_TO_KCAL = {"kcal": 1.0, "kj": 0.239006, "cal": 0.001}
MASS_TO_KG = {"kg": 1.0, "lb": 0.453592, "lbs": 0.453592, "g": 0.001}

WEIGHT_MIN_KG, WEIGHT_MAX_KG = 30.0, 300.0
CALORIES_MIN, CALORIES_MAX = 300.0, 10000.0

#: Accepted but flagged. This is the net that catches a unit mistake: a normal
#: 2130 kcal day sent as 8912 kJ lands at ~8900 if read as kcal, which is inside
#: the accept range and would otherwise pass silently, inflating TDEE by 4.184x
#: while every screen kept looking plausible.
WARN_CALORIES_LOW, WARN_CALORIES_HIGH = 800.0, 6000.0

#: HealthKit stores quantities as float32, so a scale reading of 95.8 arrives as
#: 95.80000305175781. Round at the boundary so what is stored is what the scale
#: actually showed -- otherwise every table and tooltip inherits the noise.
WEIGHT_DP = 2
CALORIE_DP = 1

#: How far back a payload may date itself when no goal start date is known.
DEFAULT_BACKDATE_LIMIT_DAYS = 365
#: Tomorrow is allowed: a phone an hour ahead of the server is not an error.
FUTURE_LIMIT_DAYS = 1

_DATE_KEYS = ("date", "day", "timestamp")
_WEIGHT_KEYS = ("weight", "weight_kg", "body_mass")
_ENERGY_KEYS = ("energy", "calories", "dietary_energy", "kcal")
_WEIGHT_UNIT_KEYS = ("weight_unit", "weight_units", "mass_unit")
_ENERGY_UNIT_KEYS = ("energy_unit", "energy_units", "calories_unit")

MASS_TO_G = {
    "g": 1.0,
    "gram": 1.0,
    "grams": 1.0,
    "mg": 0.001,
    "kg": 1000.0,
    "oz": 28.349523125,
}
#: Steps arrive unitless from Shortcuts often enough that "" has to be a key
#: rather than a missing-unit error.
COUNT_UNITS = {"count": 1.0, "steps": 1.0, "": 1.0}

METRIC_DP = 2

#: A night is labelled by the evening it started, and the boundary is noon --
#: not DAY_ROLLOVER_HOUR. At 04:00 a night would split in two: the segment
#: starting 02:00 falls back to the previous date while the one starting 05:15
#: stays on the current one, so a single night's sleep would be reported as two
#: short ones on consecutive days. Noon puts every segment of one night, from
#: the evening through to a late waking, on the evening's date.
SLEEP_DAY_BOUNDARY_HOUR = 12

#: Health interleaves "In Bed" with the asleep states in one stream, and
#: counting it would report time reading in bed as sleep. "Awake" likewise.
SLEEP_ASLEEP_STATES = (
    "asleep",
    "asleep_core",
    "asleep_deep",
    "asleep_rem",
    "asleep_unspecified",
    "core",
    "deep",
    "rem",
)


@dataclass(frozen=True, slots=True)
class Metric:
    """One Health quantity the ingest understands.

    The registry is what makes one Shortcut serve every metric: the phone sends
    a name instead of a metric-specific key, so adding carbohydrates here costs
    nothing on the phone beyond duplicating the shortcut and changing which
    sample type it reads.
    """

    name: str
    units: dict[str, float]
    #: What the conversion table converts *to*, and therefore what is stored.
    canonical_unit: str
    #: What a payload that omits `unit` is assumed to be in.
    default_unit: str
    #: "first" takes the earliest reading of the day (a morning weigh-in);
    #: "sum" totals every sample (meals, steps); "duration" totals the time
    #: each sample COVERS, for category samples that carry a state instead of
    #: a number.
    aggregate: str
    aliases: tuple[str, ...] = ()
    #: Duration metrics only: the states that count toward the total. Every
    #: other state is skipped rather than rejected -- Health interleaves them
    #: in one stream, so "In Bed" arriving alongside "Asleep" is normal data.
    states: tuple[str, ...] = ()
    #: Which local hour starts a new day for this metric. None uses the
    #: payload's rollover (04:00), which is right for a weigh-in and wrong for
    #: sleep -- see SLEEP_DAY_BOUNDARY_HOUR.
    day_boundary_hour: int | None = None
    #: The `daily_logs` column this feeds, when the TDEE maths is built on it.
    #: None means it lands in `daily_metrics` and nothing derives from it yet --
    #: collected now so the history exists when something does.
    column: str | None = None


METRICS: tuple[Metric, ...] = (
    Metric(
        "weight",
        MASS_TO_KG,
        "kg",
        "kg",
        "first",
        ("body_mass", "weight_kg", "body_weight"),
        column="weight_kg",
    ),
    Metric(
        "dietary_energy",
        ENERGY_TO_KCAL,
        "kcal",
        "kcal",
        "sum",
        (
            "energy",
            "calories",
            "kcal",
            "dietary_energy_consumed",
            # Shortcuts labels this type "Dietary Calories" on some iOS
            # versions and "Dietary Energy" on others; both pick the same
            # HealthKit samples.
            "dietary_calories",
        ),
        column="calories",
    ),
    Metric(
        "carbohydrates",
        MASS_TO_G,
        "g",
        "g",
        "sum",
        ("carbs", "carbohydrate", "dietary_carbohydrates"),
    ),
    Metric("protein", MASS_TO_G, "g", "g", "sum", ("dietary_protein",)),
    Metric(
        "fat",
        MASS_TO_G,
        "g",
        "g",
        "sum",
        ("dietary_fat", "dietary_fat_total", "total_fat", "fat_total"),
    ),
    Metric(
        "fiber",
        MASS_TO_G,
        "g",
        "g",
        "sum",
        ("fibre", "dietary_fiber", "dietary_fibre"),
    ),
    Metric("sugar", MASS_TO_G, "g", "g", "sum", ("dietary_sugar",)),
    Metric("steps", COUNT_UNITS, "count", "count", "sum", ("step_count",)),
    Metric(
        "sleep",
        {"min": 1.0},
        "min",
        "min",
        "duration",
        ("sleep_analysis", "time_asleep"),
        states=SLEEP_ASLEEP_STATES,
        day_boundary_hour=SLEEP_DAY_BOUNDARY_HOUR,
    ),
)


def _normalise_metric(value) -> str:
    """Fold the several spellings of one Health sample type onto one key.

    Shortcuts shows these as display names -- "Dietary Carbohydrates", "Body
    Mass" -- and typing the exact canonical string on a phone keyboard is
    exactly the kind of thing that fails at 07:00 with no one watching.
    """
    return re.sub(r"[^a-z0-9]+", "_", str(value).strip().lower()).strip("_")


_METRIC_BY_NAME: dict[str, Metric] = {}
for _metric in METRICS:
    for _key in (_metric.name, *_metric.aliases):
        _METRIC_BY_NAME[_normalise_metric(_key)] = _metric


def resolve_metric(value) -> Metric:
    """Unknown metrics are a hard reject, never a silent drop.

    A typo'd sample type that parsed to nothing would look exactly like a
    working push with no data in Health -- and the phone would keep sending it
    daily while the history quietly stayed empty.
    """
    key = _normalise_metric(value)
    metric = _METRIC_BY_NAME.get(key)
    if metric is None:
        known = ", ".join(m.name for m in METRICS)
        raise PayloadError(f"metric: {value!r} is not one of {known}")
    return metric


@dataclass(frozen=True, slots=True)
class DayValues:
    date: date
    weight_kg: float | None = None
    calories: float | None = None


@dataclass(frozen=True, slots=True)
class MetricValue:
    """A day's figure for a metric with no column of its own (yet)."""

    date: date
    metric: str
    value: float
    unit: str


@dataclass(frozen=True, slots=True)
class ParseResult:
    days: list[DayValues]
    errors: list[str]
    #: Accepted, but worth a human look. Never affects the recorded status --
    #: warnings must not make a working ingest look broken.
    warnings: list[str] = field(default_factory=list)
    metrics: list[MetricValue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def warnings_for(days: list[DayValues]) -> list[str]:
    out: list[str] = []
    for day in days:
        if day.calories is None:
            continue
        if not WARN_CALORIES_LOW <= day.calories <= WARN_CALORIES_HIGH:
            out.append(
                f"{day.date.isoformat()}: {day.calories:.0f} kcal is outside the "
                f"usual {WARN_CALORIES_LOW:.0f}-{WARN_CALORIES_HIGH:.0f} range -- "
                "check energy_unit if this looks like kJ read as kcal"
            )
    return out


class PayloadError(ValueError):
    """A whole-body problem, as opposed to one bad day inside a good payload."""


def make_day(day: date, weight_kg: float | None, calories: float | None) -> DayValues:
    """The single place a DayValues is built, so rounding cannot be forgotten."""
    return DayValues(
        date=day,
        weight_kg=None if weight_kg is None else round(weight_kg, WEIGHT_DP),
        calories=None if calories is None else round(calories, CALORIE_DP),
    )


def _first(entry: dict, keys: tuple[str, ...]):
    for key in keys:
        if key in entry and entry[key] not in (None, ""):
            return entry[key]
    return None


def _as_float(value, field: str) -> float:
    """Shortcuts sends numbers as strings often enough to be worth handling."""
    try:
        number = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        raise PayloadError(f"{field}: {value!r} is not a number") from None
    # "nan" and "inf" are floats to Python. SQLite stores the first as NULL and
    # the second as something no total recovers from.
    if not math.isfinite(number):
        raise PayloadError(f"{field}: {value!r} is not a number")
    return number


def _resolve_moment(
    value, *, rollover_hour: int = DAY_ROLLOVER_HOUR
) -> tuple[date, datetime | None]:
    """The date the human experienced, taken from the timestamp AS SENT, plus
    the moment itself where one was given (used to order samples within a day).

    Never converts to UTC first. A 00:30 CEST meal logged before bed is 22:30 on
    the *previous* day in UTC; convert it and those calories land on the wrong
    day, one weekly bucket is short-changed while its neighbour gets a bonus, and
    the TDEE for both weeks is quietly wrong. The Netherlands changes offset on
    2026-10-25 and 2027-03-28, so this is not hypothetical.
    """
    if isinstance(value, datetime):
        day = value.date()
        return (day - timedelta(days=1) if value.hour < rollover_hour else day, value)
    if isinstance(value, date):
        return value, None

    text = str(value).strip()
    if not text:
        raise PayloadError("date: missing")

    # A plain calendar date carries no time, so no rollover applies.
    try:
        return date.fromisoformat(text), None
    except ValueError:
        pass

    # Tolerate "2026-09-14 07:12:00 +0200" alongside strict ISO-8601.
    normalised = text.replace(" ", "T", 1)
    if normalised.endswith("Z"):
        normalised = normalised[:-1] + "+00:00"
    normalised = re.sub(r"\s+([+-]\d{2}:?\d{2})$", r"\1", normalised)

    try:
        moment = datetime.fromisoformat(normalised)
    except ValueError:
        raise PayloadError(f"date: {text!r} is not a recognisable date") from None

    if moment.year < 2:
        # Year 1 is how some date pickers spell "empty", and it has no yesterday.
        raise PayloadError(f"date: {text!r} is not a recognisable date")
    day = moment.date()
    if moment.hour < rollover_hour:
        day -= timedelta(days=1)
    return day, moment


def _clock_order(moment: datetime | None, day: date) -> datetime:
    """A key for "earliest of the day", on the time as the person's clock read it.

    The offset is dropped because one payload may carry it on some samples and
    not on others, and Python refuses to compare the two.
    """
    if moment is None:
        return datetime.combine(day, datetime.min.time())
    return moment.replace(tzinfo=None)


def parse_local_date(value, *, rollover_hour: int = DAY_ROLLOVER_HOUR) -> date:
    return _resolve_moment(value, rollover_hour=rollover_hour)[0]


def _convert(value, unit, table: dict[str, float], field: str) -> float:
    key = str(unit).strip().lower()
    if key not in table:
        # A hard reject, never a silent pass-through with an assumed unit.
        raise PayloadError(f"{field}: unknown unit {unit!r}")
    return _as_float(value, field) * table[key]


def _accept_energy(value: float, day: date) -> tuple[float | None, str | None]:
    """Below the floor is absence, not a fault; above the ceiling is a fault.

    A day with one snack logged, or none yet, is incomplete logging rather than a
    bad reading -- and once a whole week is pushed daily, calling that an error
    would mark almost every payload as failed and drown the signal that tells us
    ingestion has actually broken. It still does not reach the TDEE maths, which
    requires a day to carry both values.
    """
    if value < CALORIES_MIN:
        return None, None
    if value <= CALORIES_MAX:
        return value, None
    return None, f"{day.isoformat()} energy: {value:.0f} kcal is above the ceiling"


def _parse_entry(
    entry: dict,
    *,
    today: date,
    earliest: date,
    rollover_hour: int,
) -> tuple[DayValues, list[str]]:
    """Returns the day plus any per-FIELD problems.

    A bad field costs only that field, never the whole day. The 07:00 push has a
    real weight and a dietary-energy total of zero because nothing has been eaten
    yet; rejecting the day outright would throw the weigh-in away every morning.
    """
    if not isinstance(entry, dict):
        raise PayloadError(f"expected an object, got {type(entry).__name__}")

    raw_date = _first(entry, _DATE_KEYS)
    if raw_date is None:
        raise PayloadError("date: missing")
    day = parse_local_date(raw_date, rollover_hour=rollover_hour)

    if day < earliest or day > today + timedelta(days=FUTURE_LIMIT_DAYS):
        raise PayloadError(f"date: {day.isoformat()} is outside the accepted range")

    field_errors: list[str] = []

    weight_kg = None
    raw_weight = _first(entry, _WEIGHT_KEYS)
    if raw_weight is not None:
        try:
            unit = _first(entry, _WEIGHT_UNIT_KEYS) or "kg"
            value = _convert(raw_weight, unit, MASS_TO_KG, "weight")
            # Exactly zero means "Health had nothing", not a bad reading.
            if value == 0:
                pass
            elif WEIGHT_MIN_KG <= value <= WEIGHT_MAX_KG:
                weight_kg = value
            else:
                field_errors.append(
                    f"{day.isoformat()} weight: {value:.1f}kg is out of range"
                )
        except PayloadError as exc:
            field_errors.append(f"{day.isoformat()} {exc}")

    calories = None
    raw_energy = _first(entry, _ENERGY_KEYS)
    if raw_energy is not None:
        try:
            unit = _first(entry, _ENERGY_UNIT_KEYS) or "kcal"
            value = _convert(raw_energy, unit, ENERGY_TO_KCAL, "energy")
            calories, note = _accept_energy(value, day)
            if note:
                field_errors.append(note)
        except PayloadError as exc:
            field_errors.append(f"{day.isoformat()} {exc}")

    if weight_kg is None and calories is None:
        raise PayloadError(
            "; ".join(field_errors)
            or f"{day.isoformat()}: no weight and no energy"
        )

    return make_day(day, weight_kg, calories), field_errors


_WEIGHT_SAMPLE_KEYS = ("weight_values", "weight_qty", "body_mass_values")
_WEIGHT_SAMPLE_DATE_KEYS = ("weight_dates", "weight_times", "body_mass_dates")
_ENERGY_SAMPLE_KEYS = ("energy_values", "calories_values", "dietary_energy_values")
_ENERGY_SAMPLE_DATE_KEYS = ("energy_dates", "calories_dates", "energy_times")

SAMPLE_KEYS = (
    _WEIGHT_SAMPLE_KEYS
    + _WEIGHT_SAMPLE_DATE_KEYS
    + _ENERGY_SAMPLE_KEYS
    + _ENERGY_SAMPLE_DATE_KEYS
)


def _as_list(value) -> list:
    """Normalise the several shapes Shortcuts produces for a list.

    A JSON body field typed as Text rather than Array does not fail -- Shortcuts
    quietly joins the whole list into one newline-separated string, sometimes
    wrapped in a single-element array. Splitting on newlines here means that very
    easy mistake costs nothing, instead of turning five readings into one
    unparseable blob. A one-element list also arrives as a bare scalar.
    """
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]

    out: list = []
    for item in items:
        if isinstance(item, str) and "\n" in item:
            out.extend(part.strip() for part in item.splitlines() if part.strip())
        else:
            out.append(item)
    return out


def _single(value, field: str):
    """A field that describes the whole request, from a phone that may send it
    once per sample.

    `metric` and `unit` are constant across a request by definition, but the
    Shortcuts action that reads them is per-sample: bind one and 38 readings
    produce 38 copies of "Dietary Carbohydrates", newline-joined. Collapsing
    that is the difference between a working push and an error on a phone
    screen, and it cannot hide a real problem -- disagreement is still fatal,
    which is what catches the other easy mistake, binding the field to the
    sample's magnitude ("57,4 g") instead of its type or unit.
    """
    items = _as_list(value)
    if not items:
        raise PayloadError(f"{field}: missing")

    distinct = {str(item).strip() for item in items}
    if len(distinct) > 1:
        return _reject_per_sample(field, distinct)
    return items[0]


def _reject_per_sample(field: str, distinct: set[str]):
    sample = ", ".join(sorted(distinct)[:3])
    raise PayloadError(
        f"{field}: one value describes the whole request, but {len(distinct)} "
        f"different ones arrived ({sample}, ...) -- this field looks bound to a "
        "per-sample detail; it wants a plain text value"
    )


def _zip_samples(
    entry: dict, value_keys, date_keys, field: str
) -> list[tuple[object, object]]:
    values = _as_list(_first(entry, value_keys))
    dates = _as_list(_first(entry, date_keys))
    if len(values) != len(dates):
        raise PayloadError(
            f"{field}: {len(values)} values but {len(dates)} dates -- "
            "the two lists must line up"
        )
    return list(zip(dates, values))


def parse_samples(
    entry: dict,
    *,
    today: date,
    earliest: date,
    rollover_hour: int,
) -> ParseResult:
    """Raw Health samples, bucketed into local days here rather than on the phone.

    Building a week of per-day totals inside Shortcuts needs a repeat loop with
    per-day date filters; sending the samples and letting the server bucket them
    keeps the phone side to a flat list of actions. It also puts the local-date
    and rollover rules in one place, under test.

    Weight takes the EARLIEST reading of each day -- the morning weigh-in, which
    is the measurement the whole method is built on. Energy is summed.
    """
    errors: list[str] = []
    weights: dict[date, tuple[datetime, float]] = {}
    energies: dict[date, float] = {}

    weight_unit = _first(entry, _WEIGHT_UNIT_KEYS) or "kg"
    energy_unit = _first(entry, _ENERGY_UNIT_KEYS) or "kcal"

    def in_window(day: date) -> bool:
        return earliest <= day <= today + timedelta(days=FUTURE_LIMIT_DAYS)

    for raw_date, raw_value in _zip_samples(
        entry, _WEIGHT_SAMPLE_KEYS, _WEIGHT_SAMPLE_DATE_KEYS, "weight"
    ):
        try:
            day, moment = _resolve_moment(raw_date, rollover_hour=rollover_hour)
            value = _convert(raw_value, weight_unit, MASS_TO_KG, "weight")
        except PayloadError as exc:
            errors.append(str(exc))
            continue
        if not in_window(day) or value == 0:
            continue
        if not WEIGHT_MIN_KG <= value <= WEIGHT_MAX_KG:
            errors.append(f"{day.isoformat()} weight: {value:.1f}kg is out of range")
            continue
        key = _clock_order(moment, day)
        if day not in weights or key < weights[day][0]:
            weights[day] = (key, value)

    for raw_date, raw_value in _zip_samples(
        entry, _ENERGY_SAMPLE_KEYS, _ENERGY_SAMPLE_DATE_KEYS, "energy"
    ):
        try:
            day, _ = _resolve_moment(raw_date, rollover_hour=rollover_hour)
            value = _convert(raw_value, energy_unit, ENERGY_TO_KCAL, "energy")
        except PayloadError as exc:
            errors.append(str(exc))
            continue
        if not in_window(day):
            continue
        # Bounds apply to the day's TOTAL, never to one meal -- a 400 kcal lunch
        # is not an out-of-range calorie figure.
        energies[day] = energies.get(day, 0.0) + value

    days: list[DayValues] = []
    for day in sorted(set(weights) | set(energies)):
        calories, note = (None, None)
        if day in energies:
            calories, note = _accept_energy(energies[day], day)
            if note:
                errors.append(note)
        weight_kg = weights[day][1] if day in weights else None
        if weight_kg is None and calories is None:
            continue
        days.append(make_day(day, weight_kg, calories))

    return ParseResult(days=days, errors=errors, warnings=warnings_for(days))


_METRIC_KEYS = ("metric", "metric_name", "sample_type")
_GENERIC_VALUE_KEYS = ("values", "value", "qty")
_GENERIC_DATE_KEYS = (
    "dates",
    "times",
    "date",
    # A sleep shortcut has two date lists, so naming the first one explicitly
    # is the obvious thing to type -- and costs nothing to accept.
    "start_dates",
    "startdates",
    "start_times",
)
_GENERIC_UNIT_KEYS = ("unit", "units")
_GENERIC_END_KEYS = ("end_dates", "enddates", "end_times", "endtimes", "ends")

#: A single segment longer than this is a pairing mistake, not a long night --
#: most likely start and end lists that do not line up.
MAX_SEGMENT_MINUTES = 24 * 60

#: Segments further apart than this belong to separate sleep episodes.
#:
#: Measured, not guessed: across a fortnight of this source every gap inside a
#: real night is exactly 15 minutes -- the seam left by quantising to a
#: quarter-hour grid -- while a forgotten Sleep Focus left 75 and 105 minute
#: gaps before a spurious morning segment. An hour sits an order of magnitude
#: above the seams and well below the breaks.
SLEEP_EPISODE_GAP_MINUTES = 60

#: Below this a "night" is more likely a nap, or a night the phone failed to
#: record at all. Warned about, never dropped -- the figure is real, it just
#: should not be read as a night's sleep without a look.
SLEEP_SHORT_NIGHT_MINUTES = 3 * 60


def _day_for(moment: datetime, boundary_hour: int) -> date:
    return moment.date() - timedelta(days=1) if moment.hour < boundary_hour else moment.date()


def parse_duration_metric(
    entry: dict,
    metric: Metric,
    *,
    today: date,
    earliest: date,
) -> ParseResult:
    """Category samples, measured from falling asleep to waking.

    Sleep carries a state ("Asleep", "In Bed") where a quantity sample carries
    a number, so there is nothing to convert -- the figure worth keeping is
    time, which needs the end of each sample as well as its start. A payload
    without `end_dates` cannot express that, and is refused rather than stored
    as something else.

    The night's value is the SPAN from the first moment asleep to the last
    moment awake, not the sum of its segments. The two differ by the brief
    wakes in between, and the span is the one that answers "how long was I
    asleep for" as a person means it. It also survives this source: an
    iPhone without a watch quantises to 15 minutes and chops a night into
    schedule-shaped pieces, so the segment boundaries are largely an artefact
    while the outer edges are real. Summing would inherit every seam; spanning
    reads only the two ends.
    """
    starts = _as_list(_first(entry, _GENERIC_DATE_KEYS))
    ends = _as_list(_first(entry, _GENERIC_END_KEYS))
    states = _as_list(_first(entry, _GENERIC_VALUE_KEYS))

    if not ends:
        raise PayloadError(
            f"{metric.name}: needs end_dates -- a category sample has no number "
            "to total, so its duration is the figure, and that cannot be "
            "computed from start times alone"
        )
    if not (len(starts) == len(ends) == len(states)):
        raise PayloadError(
            f"{metric.name}: {len(states)} values, {len(starts)} dates and "
            f"{len(ends)} end_dates -- the three lists must line up"
        )

    boundary = (
        metric.day_boundary_hour
        if metric.day_boundary_hour is not None
        else DAY_ROLLOVER_HOUR
    )
    errors: list[str] = []
    warnings: list[str] = []
    #: night -> every asleep segment in it, as (start, end)
    segments: dict[date, list[tuple[datetime, datetime]]] = {}

    for raw_state, raw_start, raw_end in zip(states, starts, ends):
        if _normalise_metric(raw_state) not in metric.states:
            continue
        try:
            _, start = _resolve_moment(raw_start, rollover_hour=boundary)
            _, end = _resolve_moment(raw_end, rollover_hour=boundary)
        except PayloadError as exc:
            errors.append(str(exc))
            continue
        if start is None or end is None:
            errors.append(
                f"{metric.name}: a calendar date carries no time, so it cannot "
                "bound a segment"
            )
            continue
        if (start.tzinfo is None) != (end.tzinfo is None):
            start, end = start.replace(tzinfo=None), end.replace(tzinfo=None)
        if end <= start:
            errors.append(
                f"{start.date().isoformat()} {metric.name}: a segment ending at "
                f"or before it starts ({raw_start} -> {raw_end})"
            )
            continue

        day = _day_for(start, boundary)
        if not (earliest <= day <= today + timedelta(days=FUTURE_LIMIT_DAYS)):
            continue
        segments.setdefault(day, []).append((start, end))

    values: list[MetricValue] = []
    for day in sorted(segments):
        episodes = _sleep_episodes(segments[day])
        spans = [(last - first).total_seconds() / 60 for first, last in episodes]
        span = max(spans)

        if span > MAX_SEGMENT_MINUTES:
            errors.append(
                f"{day.isoformat()} {metric.name}: a window of {span / 60:.1f}h "
                "-- check that values, dates and end_dates are in the same order"
            )
            continue

        if len(episodes) > 1:
            # Named rather than silently dropped: the discarded episode is
            # sometimes a genuine second sleep, and only the person who slept
            # it can say which.
            kept = episodes[spans.index(span)]
            others = "; ".join(
                f"{first:%H:%M}-{last:%H:%M}"
                for (first, last), other in zip(episodes, spans)
                if other != span
            )
            warnings.append(
                f"{day.isoformat()} {metric.name}: kept "
                f"{kept[0]:%H:%M}-{kept[1]:%H:%M} and set aside {others} -- "
                f"separated by more than {SLEEP_EPISODE_GAP_MINUTES} minutes "
                "awake, so counted as a nap rather than part of the night"
            )

        if span < SLEEP_SHORT_NIGHT_MINUTES:
            warnings.append(
                f"{day.isoformat()} {metric.name}: {span / 60:.1f}h is short for "
                "a night -- the night may not have been recorded at all"
            )

        values.append(
            MetricValue(
                date=day,
                metric=metric.name,
                value=round(span, METRIC_DP),
                unit=metric.canonical_unit,
            )
        )

    return ParseResult(days=[], errors=errors, warnings=warnings, metrics=values)


def _sleep_episodes(
    segments: list[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    """Group segments into episodes, splitting where the sleeper was up.

    Returns each episode as its outer bounds, so the seams inside one are
    spanned while a real break between two is not.
    """
    # Offsets on some segments and not on others cannot be ordered; the clock
    # readings can.
    if len({bound.tzinfo is None for pair in segments for bound in pair}) > 1:
        segments = [
            (start.replace(tzinfo=None), end.replace(tzinfo=None))
            for start, end in segments
        ]
    episodes: list[tuple[datetime, datetime]] = []
    for start, end in sorted(segments):
        if episodes and (
            start - episodes[-1][1]
        ).total_seconds() / 60 <= SLEEP_EPISODE_GAP_MINUTES:
            first, last = episodes[-1]
            episodes[-1] = (first, max(last, end))
        else:
            episodes.append((start, end))
    return episodes


def parse_metric(
    entry: dict,
    *,
    today: date,
    earliest: date,
    rollover_hour: int,
) -> ParseResult:
    """The metric-agnostic shape -- one Health quantity per request.

        {"metric": "carbohydrates", "unit": "g",
         "values": [42, 31], "dates": ["2026-09-14 08:30:00", ...]}

    The field names are fixed, so the Shortcut's JSON body is built once and
    every further metric is a duplicate of it with a different sample type
    picked. `weight_values` / `energy_values` forced a new key per metric, which
    is the whole reason this shape exists; both still parse.
    """
    if not isinstance(entry, dict):
        raise PayloadError(f"expected an object, got {type(entry).__name__}")
    metric = resolve_metric(_single(_first(entry, _METRIC_KEYS), "metric"))

    if metric.aggregate == "duration":
        # No unit to resolve: the payload's values are states, and what is
        # stored is time, which the metric fixes rather than the phone.
        return parse_duration_metric(entry, metric, today=today, earliest=earliest)

    raw_unit = _first(entry, _GENERIC_UNIT_KEYS)
    unit = metric.default_unit if raw_unit is None else _single(raw_unit, "unit")

    # The unit applies to the whole body here, unlike the per-day shape, so an
    # unknown one is a whole-body reject rather than N identical per-sample
    # errors -- and a hard reject rather than an assumed pass-through, because
    # kJ read as kcal is a 4.184x error that every screen would still flatter.
    scale = metric.units.get(str(unit).strip().lower())
    if scale is None:
        known = ", ".join(k for k in metric.units if k)
        raise PayloadError(f"{metric.name}: unknown unit {unit!r}, expected one of {known}")

    errors: list[str] = []
    first: dict[date, tuple[datetime, float]] = {}
    total: dict[date, float] = {}

    for raw_date, raw_value in _zip_samples(
        entry, _GENERIC_VALUE_KEYS, _GENERIC_DATE_KEYS, metric.name
    ):
        try:
            day, moment = _resolve_moment(raw_date, rollover_hour=rollover_hour)
            value = _as_float(raw_value, metric.name) * scale
        except PayloadError as exc:
            errors.append(str(exc))
            continue
        if not (earliest <= day <= today + timedelta(days=FUTURE_LIMIT_DAYS)):
            continue
        if value < 0:
            errors.append(f"{day.isoformat()} {metric.name}: {value} is negative")
            continue
        if metric.aggregate == "first":
            # Exactly zero means "Health had nothing", not a reading of zero.
            if value == 0:
                continue
            key = _clock_order(moment, day)
            if day not in first or key < first[day][0]:
                first[day] = (key, value)
        else:
            total[day] = total.get(day, 0.0) + value

    per_day = (
        {day: value for day, (_, value) in first.items()}
        if metric.aggregate == "first"
        else total
    )

    days: list[DayValues] = []
    values: list[MetricValue] = []

    for day in sorted(per_day):
        value = per_day[day]
        if metric.column == "weight_kg":
            if not WEIGHT_MIN_KG <= value <= WEIGHT_MAX_KG:
                errors.append(f"{day.isoformat()} weight: {value:.1f}kg is out of range")
                continue
            days.append(make_day(day, value, None))
        elif metric.column == "calories":
            # Bounds apply to the day's TOTAL, never to one meal.
            calories, note = _accept_energy(value, day)
            if note:
                errors.append(note)
            if calories is not None:
                days.append(make_day(day, None, calories))
        else:
            # No bounds: nothing derives from these yet, so there is no
            # plausible range to defend and a guess would only reject real data.
            values.append(
                MetricValue(
                    date=day,
                    metric=metric.name,
                    value=round(value, METRIC_DP),
                    unit=metric.canonical_unit,
                )
            )

    return ParseResult(
        days=days, errors=errors, warnings=warnings_for(days), metrics=values
    )


def _merge(results: list[ParseResult]) -> ParseResult:
    """Fold several single-metric results into one, one row per date.

    A body carrying both weight and energy under `metrics` must still produce a
    single day, or the second upsert would fight the first inside one request.
    """
    days: list[DayValues] = []
    seen: dict[date, int] = {}
    errors: list[str] = []
    values: list[MetricValue] = []

    for result in results:
        errors.extend(result.errors)
        values.extend(result.metrics)
        for day in result.days:
            if day.date in seen:
                previous = days[seen[day.date]]
                days[seen[day.date]] = DayValues(
                    date=day.date,
                    weight_kg=day.weight_kg
                    if day.weight_kg is not None
                    else previous.weight_kg,
                    calories=day.calories
                    if day.calories is not None
                    else previous.calories,
                )
            else:
                seen[day.date] = len(days)
                days.append(day)

    days.sort(key=lambda d: d.date)
    return ParseResult(
        days=days, errors=errors, warnings=warnings_for(days), metrics=values
    )


def _entries(payload) -> list:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("days", "data", "entries"):
            if isinstance(payload.get(key), list):
                return payload[key]
        return [payload]
    raise PayloadError(f"expected an object or array, got {type(payload).__name__}")


def parse_payload(
    payload,
    *,
    today: date,
    goal_start: date | None = None,
    rollover_hour: int = DAY_ROLLOVER_HOUR,
) -> ParseResult:
    """Parse a whole body. A bad day is skipped and reported; the rest is kept.

    One malformed reading must never cost the payload its good days -- that is
    how a week silently drops out of the TDEE average.
    """
    earliest = (goal_start or today) - timedelta(days=DEFAULT_BACKDATE_LIMIT_DAYS)

    # The metric-named shape is checked first, and `metrics` before a bare
    # `metric`: `_entries` would otherwise treat a list under a known key as
    # per-day objects and reject every one of them.
    if isinstance(payload, dict) and isinstance(payload.get("metrics"), list):
        return _merge(
            [
                parse_metric(
                    entry, today=today, earliest=earliest, rollover_hour=rollover_hour
                )
                for entry in payload["metrics"]
            ]
        )

    # Keyed on the key being PRESENT, not on it holding a value. A field
    # cleared on the phone but not yet retyped sends "", and treating that as
    # absent drops the body through to the per-day shape, which rejects it for
    # a missing `date` -- naming a field the payload never had, at HTTP 200.
    # That misleading failure is the exact thing this shape exists to avoid.
    if isinstance(payload, dict) and any(key in payload for key in _METRIC_KEYS):
        return parse_metric(
            payload, today=today, earliest=earliest, rollover_hour=rollover_hour
        )

    if isinstance(payload, dict) and any(key in payload for key in SAMPLE_KEYS):
        return parse_samples(
            payload, today=today, earliest=earliest, rollover_hour=rollover_hour
        )

    days: list[DayValues] = []
    errors: list[str] = []
    seen: dict[date, int] = {}

    for entry in _entries(payload):
        try:
            parsed, field_errors = _parse_entry(
                entry, today=today, earliest=earliest, rollover_hour=rollover_hour
            )
        except PayloadError as exc:
            errors.append(str(exc))
            continue
        errors.extend(field_errors)

        # A payload repeating a date collapses into one row, last value winning,
        # so the upsert never fights itself inside a single request.
        if parsed.date in seen:
            index = seen[parsed.date]
            previous = days[index]
            days[index] = DayValues(
                date=parsed.date,
                weight_kg=parsed.weight_kg
                if parsed.weight_kg is not None
                else previous.weight_kg,
                calories=parsed.calories
                if parsed.calories is not None
                else previous.calories,
            )
        else:
            seen[parsed.date] = len(days)
            days.append(parsed)

    return ParseResult(days=days, errors=errors, warnings=warnings_for(days))
