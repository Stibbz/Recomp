"""Paste-import parser for backfilling daily logs.

A fallback path, not the primary one -- ingestion is automated. It exists so a
gap (a week the phone missed, or history from before the app) can be filled by
pasting rows out of a spreadsheet.

Pure functions over plain data; no database access.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from ..clock import EARLIEST_DATE
from .healthexport import (
    CALORIES_MAX,
    CALORIES_MIN,
    FUTURE_LIMIT_DAYS,
    WEIGHT_MAX_KG,
    WEIGHT_MIN_KG,
    DayValues,
)

def split_cells(line: str) -> list[str]:
    """Pick ONE separator per line, most specific first.

    A Dutch spreadsheet exports `14-09-2026;93,8;2130` -- semicolon-separated
    with a decimal comma. Splitting on every candidate at once would turn `93,8`
    into two cells and silently import a weight of 93kg.
    """
    for separator in (";", "\t"):
        if separator in line:
            return [cell.strip() for cell in line.split(separator)]
    return [cell.strip() for cell in line.split(",")]

_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
#: Day-first, matching the Dutch convention. 03/04 is 3 April, never 4 March.
_DAY_FIRST = re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$")


@dataclass(frozen=True, slots=True)
class ImportResult:
    days: list[DayValues]
    errors: list[str]

    @property
    def ok(self) -> bool:
        return not self.errors


def parse_date(text: str) -> date:
    text = text.strip()
    iso = _ISO.match(text)
    if iso:
        year, month, day = (int(part) for part in iso.groups())
        return date(year, month, day)

    day_first = _DAY_FIRST.match(text)
    if day_first:
        day, month, year = (int(part) for part in day_first.groups())
        return date(year, month, day)

    raise ValueError(f"{text!r} is not a date I recognise (use YYYY-MM-DD)")


def _number(text: str) -> float | None:
    text = text.strip().replace(",", ".")
    if not text or text in {"-", "--"}:
        return None
    return float(text)


def parse_pasted_rows(text: str, *, today: date | None = None) -> ImportResult:
    """`date, weight, calories` per line. Blank cells leave that field alone.

    A date before EARLIEST_DATE or after `today` is a mistyped year. It is
    reported and skipped: the trend is drawn from the first logged day, so one
    such row stretches every chart over centuries.
    """
    days: list[DayValues] = []
    errors: list[str] = []
    seen: set[date] = set()

    for number, line in enumerate(text.lstrip("\ufeff").splitlines(), start=1):
        raw = line.strip()
        if not raw:
            continue

        cells = split_cells(raw)
        # Tolerate a header row rather than reporting it as broken.
        if number == 1 and cells and not any(ch.isdigit() for ch in cells[0]):
            continue
        if len(cells) < 2:
            errors.append(f"line {number}: expected at least a date and a value")
            continue

        try:
            day = parse_date(cells[0])
            weight = _number(cells[1]) if len(cells) > 1 else None
            calories = _number(cells[2]) if len(cells) > 2 else None
        except ValueError as exc:
            errors.append(f"line {number}: {exc}")
            continue

        too_late = today is not None and day > today + timedelta(days=FUTURE_LIMIT_DAYS)
        if day < EARLIEST_DATE or too_late:
            errors.append(f"line {number}: {day.isoformat()} is not a plausible date")
            continue

        if weight is not None and not WEIGHT_MIN_KG <= weight <= WEIGHT_MAX_KG:
            errors.append(f"line {number}: weight {weight} is out of range")
            weight = None
        if calories is not None and not CALORIES_MIN <= calories <= CALORIES_MAX:
            errors.append(f"line {number}: calories {calories} are out of range")
            calories = None

        if weight is None and calories is None:
            continue
        if day in seen:
            errors.append(f"line {number}: {day.isoformat()} appears more than once")
            continue

        seen.add(day)
        days.append(DayValues(date=day, weight_kg=weight, calories=calories))

    return ImportResult(days=days, errors=errors)
