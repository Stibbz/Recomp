"""daily_logs CRUD and paste import (BUILD_SPEC §7)."""

from __future__ import annotations

from datetime import date as Date

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..deps import current_user
from ..models import DailyLog, User, utcnow
from ..schemas import DailyLogIn, DailyLogOut, ImportOut
from ..services.pasteimport import parse_pasted_rows
from .ingest import SOURCE_MANUAL, upsert_daily_log

router = APIRouter(prefix="/api/daily", tags=["daily"])

SOURCE_IMPORT = "import"


@router.get("", response_model=list[DailyLogOut])
async def list_daily(
    from_: Date | None = None,
    to: Date | None = None,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> list[DailyLog]:
    query = select(DailyLog).where(DailyLog.user_id == user.id)
    if from_ is not None:
        query = query.where(DailyLog.date >= from_)
    if to is not None:
        query = query.where(DailyLog.date <= to)
    rows = await db.scalars(query.order_by(DailyLog.date))
    return list(rows)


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
    result = parse_pasted_rows(body)
    for day in result.days:
        await upsert_daily_log(db, user.id, day, source=SOURCE_IMPORT)
    await db.commit()

    return ImportOut(
        days_written=len(result.days),
        dates=[d.date for d in result.days],
        errors=result.errors,
    )
