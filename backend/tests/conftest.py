from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.services.tdee import DailyRecord

#: BUILD_SPEC §11 Phase 2 / HANDOVER §2.5 -- user 1's seed goal.
#: 2026-09-14 is a Monday, so goal weeks align with ISO weeks.
SEED_START_DATE = date(2026, 9, 14)
SEED_START_WEIGHT = 94.0
SEED_TARGET_DATE = date(2027, 7, 5)
SEED_TARGET_WEIGHT = 80.5

#: Checkpoint target weights are the midpoints of the handover's ranges
#: (88-89, 83-84, 80-81 kg).
SEED_CHECKPOINTS = [(14, 88.5), (28, 83.5), (42, 80.5)]


@pytest.fixture
def seed_goal() -> dict:
    return {
        "start_date": SEED_START_DATE,
        "start_weight_kg": SEED_START_WEIGHT,
        "target_date": SEED_TARGET_DATE,
        "target_weight_kg": SEED_TARGET_WEIGHT,
        "checkpoints": SEED_CHECKPOINTS,
    }


def goal_week_start(week: int, start: date = SEED_START_DATE) -> date:
    return start + timedelta(days=7 * week)


def week_records(
    week: int,
    *,
    weight: float | None,
    calories: float | None,
    days: int = 7,
    start: date = SEED_START_DATE,
) -> list[DailyRecord]:
    """`days` consecutive complete records from the Monday of goal week `week`."""
    monday = goal_week_start(week, start)
    return [
        DailyRecord(date=monday + timedelta(days=i), weight_kg=weight, calories=calories)
        for i in range(days)
    ]
