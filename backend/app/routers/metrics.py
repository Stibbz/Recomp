"""Derived numbers (BUILD_SPEC §7).

Thin: every computation lives in `services/` as a pure function. This layer only
loads rows, hands them over, and shapes the response.
"""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..db import get_session
from ..deps import current_user
from ..models import DailyLog, Goal, ProgressEntry, User
from ..schemas import (
    CheckpointOut,
    CheckpointProgressOut,
    NoteOut,
    SummaryOut,
    TdeeOut,
    TrendOut,
    TrendPointOut,
    WeeklyTdeeOut,
)
from ..services import metrics as encouraging
from ..services.goalline import build_anchors, goal_weight_at, week_of
from ..services.tdee import (
    DEFAULT_KCAL_PER_KG,
    DEFAULT_ROLLING_WEEKS,
    DailyRecord,
    bucket_daily_logs,
    headline_tdee,
    weekly_tdee_series,
)
from ..services.trend import trend_series, weights_by_date

router = APIRouter(prefix="/api/metrics", tags=["metrics"])


async def _records(db: AsyncSession, user: User) -> list[DailyRecord]:
    rows = await db.scalars(
        select(DailyLog).where(DailyLog.user_id == user.id).order_by(DailyLog.date)
    )
    return [
        DailyRecord(date=r.date, weight_kg=r.weight_kg, calories=r.calories)
        for r in rows
    ]


def _today() -> Date:
    """Matches the ingest endpoint's clock. The container runs UTC, so between
    midnight and 02:00 local this is still yesterday -- harmless here, because
    every metric that keys on today already tolerates today being unlogged."""
    return datetime.now(timezone.utc).date()


async def _active_goal(db: AsyncSession, user: User) -> Goal | None:
    return await db.scalar(
        select(Goal)
        .where(Goal.user_id == user.id, Goal.is_active.is_(True))
        .options(selectinload(Goal.checkpoints))
    )


def _anchors(goal: Goal) -> list:
    return build_anchors(
        start_weight_kg=goal.start_weight_kg,
        start_date=goal.start_date,
        target_weight_kg=goal.target_weight_kg,
        target_date=goal.target_date,
        checkpoints=[(c.week_number, c.target_weight_kg) for c in goal.checkpoints],
    )


@router.get("/tdee", response_model=TdeeOut)
async def read_tdee(
    user: User = Depends(current_user), db: AsyncSession = Depends(get_session)
) -> TdeeOut:
    goal = await _active_goal(db, user)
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


@router.get("/trend", response_model=TrendOut)
async def read_trend(
    user: User = Depends(current_user), db: AsyncSession = Depends(get_session)
) -> TrendOut:
    """Trend and goal line against one shared date axis (§7).

    Aligning them here rather than in the chart means the fill between the two
    lines is a straight per-index comparison -- the one place a client-side
    date join would silently draw the wrong story.
    """
    rows = await db.scalars(
        select(DailyLog).where(DailyLog.user_id == user.id).order_by(DailyLog.date)
    )
    logs = list(rows)
    weights = weights_by_date([(r.date, r.weight_kg) for r in logs])
    goal = await _active_goal(db, user)

    if not logs and goal is None:
        return TrendOut(points=[])

    today = _today()
    logged_days = [r.date for r in logs]
    start = min(logged_days) if logged_days else today
    end = max([*logged_days, today])
    if goal is not None:
        # The axis spans the whole goal, not just the logged past: the goal line
        # running on past today is what makes the chart a plan rather than a
        # record. The trend simply stops where the data does.
        start = min(start, goal.start_date)
        end = max(end, goal.target_date)

    anchors = _anchors(goal) if goal is not None else []
    week_origin = goal.start_date if goal is not None else start

    points = [
        TrendPointOut(
            date=p.date,
            raw=p.raw,
            trend=p.trend,
            goal=(
                goal_weight_at(anchors, (p.date - week_origin).days / 7)
                if anchors
                else None
            ),
            week=week_of(p.date, week_origin),
        )
        for p in trend_series(weights, start, end)
    ]

    return TrendOut(
        start_date=goal.start_date if goal is not None else start,
        goal_id=goal.id if goal is not None else None,
        points=points,
    )


@router.get("/summary", response_model=SummaryOut)
async def read_summary(
    user: User = Depends(current_user), db: AsyncSession = Depends(get_session)
) -> SummaryOut:
    """The encouraging metrics of §3.6.

    Everything here reads the trend, never a single day's scale reading, and
    nothing here reads bodyfat.
    """
    today = _today()
    rows = await db.scalars(
        select(DailyLog).where(DailyLog.user_id == user.id).order_by(DailyLog.date)
    )
    logs = list(rows)
    weights = weights_by_date([(r.date, r.weight_kg) for r in logs])
    goal = await _active_goal(db, user)

    logged_days = [r.date for r in logs]
    axis_start = min(logged_days, default=today)
    if goal is not None:
        axis_start = min(axis_start, goal.start_date)
    axis_end = max([*logged_days, today])
    trend_by_date = {
        p.date: p.trend for p in trend_series(weights, axis_start, axis_end)
    }

    trend_now = trend_by_date.get(today)
    direction = encouraging.trend_direction(
        trend_now, trend_by_date.get(today - timedelta(days=7))
    )
    slope = encouraging.trend_slope(trend_by_date, today)
    streak = encouraging.logging_streak(
        [r.date for r in logs if r.calories is not None], today
    )

    if goal is None:
        return SummaryOut(
            as_of=today,
            logging_streak=streak,
            trend_now=trend_now,
            direction=direction.band,
            direction_delta_kg=direction.delta_kg,
            direction_text=direction.text,
            personal_best=False,
            pace=encouraging.PACE_ON_PACE,
            pace_text="no goal set yet",
            notes=await _notes(db, user),
        )

    losing = goal.target_weight_kg < goal.start_weight_kg
    anchors = _anchors(goal)
    current_week = week_of(today, goal.start_date)
    pace = encouraging.pace_vs_plan(
        trend_now,
        goal_weight_at(anchors, (today - goal.start_date).days / 7),
        losing=losing,
        trend_slope_kg=slope,
    )

    return SummaryOut(
        as_of=today,
        logging_streak=streak,
        trend_now=trend_now,
        direction=direction.band,
        direction_delta_kg=direction.delta_kg,
        direction_text=direction.text,
        progress_pct=encouraging.progress_toward_goal(
            goal.start_weight_kg, goal.target_weight_kg, trend_now
        ),
        personal_best=encouraging.is_personal_best(
            trend_by_date, today, losing=losing
        ),
        pace=pace.status,
        pace_delta_kg=pace.delta_kg,
        pace_text=pace.text,
        consistency=encouraging.consistency(
            [r.date for r in logs], goal.start_date, today
        ),
        current_week=current_week,
        checkpoints=_checkpoint_progress(goal, anchors, trend_by_date, today, losing),
        notes=await _notes(db, user),
    )


def _checkpoint_progress(
    goal: Goal,
    anchors: list,
    trend_by_date: dict[Date, float | None],
    today: Date,
    losing: bool,
) -> list[CheckpointProgressOut]:
    """Each checkpoint against the trend on the day it falls.

    `reached` stays null for a future checkpoint and for one whose week has no
    trend -- an unanswered question, not a failure.
    """
    out: list[CheckpointProgressOut] = []
    for c in sorted(goal.checkpoints, key=lambda c: c.week_number):
        day = goal.start_date + timedelta(days=7 * c.week_number)
        is_past = day <= today
        trend_then = trend_by_date.get(min(day, today)) if is_past else None
        target = c.target_weight_kg
        if target is None:
            target = goal_weight_at(anchors, c.week_number)

        reached = None
        if is_past and trend_then is not None and c.target_weight_kg is not None:
            reached = (
                trend_then <= c.target_weight_kg
                if losing
                else trend_then >= c.target_weight_kg
            )

        out.append(
            CheckpointProgressOut(
                checkpoint=CheckpointOut.model_validate(c),
                date=day,
                target_weight_kg=target,
                trend_at_week=trend_then,
                reached=reached,
                is_past=is_past,
            )
        )
    return out


async def _notes(db: AsyncSession, user: User) -> list[NoteOut]:
    """Notes resurface on the Goal screen, so "jeans fit looser" from six weeks
    ago does not stay buried (§3.6)."""
    rows = await db.scalars(
        select(ProgressEntry).where(ProgressEntry.user_id == user.id)
    )
    notes = encouraging.notes_timeline([(r.date, r.notes) for r in rows])
    return [NoteOut(date=n.date, text=n.text) for n in notes]
