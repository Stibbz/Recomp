"""Derived numbers (BUILD_SPEC §7).

Thin: every computation lives in `services/` as a pure function. This layer only
loads rows, hands them over, and shapes the response.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..deps import current_user
from ..models import DailyLog, Goal, User
from ..schemas import TdeeOut, WeeklyTdeeOut
from ..services.tdee import (
    DEFAULT_KCAL_PER_KG,
    DEFAULT_ROLLING_WEEKS,
    DailyRecord,
    bucket_daily_logs,
    headline_tdee,
    weekly_tdee_series,
)

router = APIRouter(prefix="/api/metrics", tags=["metrics"])


async def _records(db: AsyncSession, user: User) -> list[DailyRecord]:
    rows = await db.scalars(
        select(DailyLog).where(DailyLog.user_id == user.id).order_by(DailyLog.date)
    )
    return [
        DailyRecord(date=r.date, weight_kg=r.weight_kg, calories=r.calories)
        for r in rows
    ]


@router.get("/tdee", response_model=TdeeOut)
async def read_tdee(
    user: User = Depends(current_user), db: AsyncSession = Depends(get_session)
) -> TdeeOut:
    goal = await db.scalar(
        select(Goal).where(Goal.user_id == user.id, Goal.is_active.is_(True))
    )
    kcal_per_kg = goal.kcal_per_kg if goal else DEFAULT_KCAL_PER_KG
    rolling_weeks = goal.tdee_rolling_weeks if goal else DEFAULT_ROLLING_WEEKS

    buckets = bucket_daily_logs(await _records(db, user))
    series = weekly_tdee_series(buckets, kcal_per_kg)
    headline = headline_tdee(series, rolling_weeks)

    by_key = {w.bucket.key: w for w in series}
    weeks = [
        WeeklyTdeeOut(
            iso_year=b.iso_year,
            iso_week=b.iso_week,
            midpoint_date=b.midpoint_date,
            days_with_weight=b.days_with_weight,
            days_with_calories=b.days_with_calories,
            n_complete=b.n_complete,
            avg_weight_kg=b.avg_weight_kg,
            avg_calories=b.avg_calories,
            confidence=b.confidence,
            tdee=by_key[b.key].tdee if b.key in by_key else None,
            interval_days=by_key[b.key].interval_days if b.key in by_key else None,
        )
        # Every bucket is listed, including the excluded 'low' ones -- the weekly
        # table is where you find out WHY a week did not count.
        for b in buckets
    ]

    return TdeeOut(
        value=headline.value,
        reason=headline.reason,
        have=headline.have,
        need=headline.need,
        kcal_per_kg=kcal_per_kg,
        weeks=weeks,
    )
