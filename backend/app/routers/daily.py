"""daily_logs CRUD and paste import (BUILD_SPEC §7)."""

from __future__ import annotations

from datetime import date as Date

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..clock import today
from ..db import get_session
from ..deps import current_user
from ..models import DailyLog, Goal, User, utcnow
from ..schemas import (
    DailyFlags,
    DailyLogIn,
    DailyLogOut,
    ExcludeRange,
    ImportOut,
)
from ..services.pasteimport import parse_pasted_rows
from ..services.tdee import DailyRecord, classify_cells
from .ingest import SOURCE_MANUAL, upsert_daily_log

router = APIRouter(prefix="/api/daily", tags=["daily"])

SOURCE_IMPORT = "import"


@router.get("", response_model=list[DailyLogOut])
async def list_daily(
    from_: Date | None = Query(default=None, alias="from"),
    to: Date | None = None,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> list[DailyLogOut]:
    """Every day, with each value's state attached.

    The states are what the Data tab colours by, and they are computed against
    the whole history rather than the requested slice -- "far off your trend"
    is meaningless if the trend is only fitted to the fortnight on screen.
    """
    query = select(DailyLog).where(DailyLog.user_id == user.id)
    rows = list(await db.scalars(query.order_by(DailyLog.date)))

    goal = await db.scalar(
        select(Goal).where(Goal.user_id == user.id, Goal.is_active.is_(True))
    )
    states = {
        s.date: s
        for s in classify_cells(
            [
                DailyRecord(
                    date=r.date,
                    weight_kg=r.weight_kg,
                    calories=r.calories,
                    weight_excluded=r.weight_excluded,
                    calories_excluded=r.calories_excluded,
                )
                for r in rows
            ],
            today(),
            goal_start=goal.start_date if goal else None,
        )
    }

    out: list[DailyLogOut] = []
    for r in rows:
        if from_ is not None and r.date < from_:
            continue
        if to is not None and r.date > to:
            continue
        row = DailyLogOut.model_validate(r)
        state = states.get(r.date)
        if state is not None:
            row.weight_state = state.weight_state
            row.calories_state = state.calories_state
            row.weight_note = state.weight_note
            row.calories_note = state.calories_note
        out.append(row)
    return out


@router.patch("/{day}/flags", response_model=DailyLogOut)
async def set_flags(
    day: Date,
    body: DailyFlags,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> DailyLog:
    """Switch a value off, or back on.

    Per value, not per day: a night out where the food log was abandoned is not
    a low-intake day, but that morning's weigh-in is still good data.
    """
    row = await db.scalar(
        select(DailyLog).where(DailyLog.user_id == user.id, DailyLog.date == day)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="no such day")

    for field, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(row, field, value)
    await db.commit()
    await db.refresh(row)
    return row


@router.post("/exclude-range", response_model=list[DailyLogOut])
async def exclude_range(
    body: ExcludeRange,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> list[DailyLog]:
    """Switch off a stretch in one action.

    Exists for the opening-water-weight case: a drastic diet change sheds water
    in the first days, and read as fat that implies an enormous TDEE. It is the
    most-reported failure of the spreadsheet this replaces, where every user
    fixed it by deleting their first week by hand.
    """
    rows = list(
        await db.scalars(
            select(DailyLog).where(
                DailyLog.user_id == user.id,
                DailyLog.date >= body.from_date,
                DailyLog.date <= body.to_date,
            )
        )
    )
    if body.dates is not None:
        wanted = set(body.dates)
        rows = [r for r in rows if r.date in wanted]
    for row in rows:
        if body.weight:
            row.weight_excluded = body.excluded
        if body.calories:
            row.calories_excluded = body.excluded
    await db.commit()
    return rows


@router.post("", response_model=DailyLogOut)
async def write_daily(
    body: DailyLogIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> DailyLog:
    """Manual write: an explicit SET, so a field can be cleared.

    Marking the touched fields 'manual' is what stops the next ingest from
    quietly undoing the correction (§5.4).
    """
    sent = body.model_dump(exclude_unset=True)
    row = await db.scalar(
        select(DailyLog).where(
            DailyLog.user_id == user.id, DailyLog.date == body.date
        )
    )
    if row is None:
        row = DailyLog(user_id=user.id, date=body.date)
        db.add(row)

    if "weight_kg" in sent:
        row.weight_kg = body.weight_kg
        row.weight_source = SOURCE_MANUAL if body.weight_kg is not None else None
    if "calories" in sent:
        row.calories = body.calories
        row.calories_source = SOURCE_MANUAL if body.calories is not None else None
    row.updated_at = utcnow()

    await db.commit()
    await db.refresh(row)
    return row


@router.delete("/{day}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_daily(
    day: Date,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> None:
    result = await db.execute(
        delete(DailyLog).where(DailyLog.user_id == user.id, DailyLog.date == day)
    )
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="no log for that date")
    await db.commit()


@router.post("/import", response_model=ImportOut)
async def import_daily(
    body: str = Body(..., media_type="text/plain"),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> ImportOut:
    """Backfill from pasted rows. A fallback path -- ingestion is automated.

    Imported values are marked 'import' rather than 'manual', so a later ingest
    from Health (the source of truth) still corrects them.
    """
    result = parse_pasted_rows(body, today=today())
    for day in result.days:
        await upsert_daily_log(db, user.id, day, source=SOURCE_IMPORT)
    await db.commit()

    return ImportOut(
        days_written=len(result.days),
        dates=[d.date for d in result.days],
        errors=result.errors,
    )
