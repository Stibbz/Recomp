"""Ingest payload parser (BUILD_SPEC §5.1, §5.3).

The payload contract is ours, not a vendor's -- the phones post from an iOS
Shortcut, so this parses a shape we defined rather than one we discovered:

    {"date": "2026-09-14", "weight": 93.8, "energy": 8912, "energy_unit": "kJ"}

A body may be one such object, a bare array of them, or {"days": [...]}.
Aliases are accepted because a Shortcut's JSON is hand-assembled on a phone and
`weight_kg` / `calories` are the obvious things to type.

Pure functions over plain data; no database access.
"""

from __future__ import annotations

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


@dataclass(frozen=True, slots=True)
class DayValues:
    date: date
    weight_kg: float | None = None
    calories: float | None = None


@dataclass(frozen=True, slots=True)
class ParseResult:
    days: list[DayValues]
    errors: list[str]
    #: Accepted, but worth a human look. Never affects the recorded status --
    #: warnings must not make a working ingest look broken.
    warnings: list[str] = field(default_factory=list)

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
        return float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        raise PayloadError(f"{field}: {value!r} is not a number") from None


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

    day = moment.date()
    if moment.hour < rollover_hour:
        day -= timedelta(days=1)
    return day, moment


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
        key = moment or datetime.combine(day, datetime.min.time())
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
