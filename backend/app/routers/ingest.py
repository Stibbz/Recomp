"""POST /api/ingest -- BUILD_SPEC §5.2 stage 1.

Log first, parse second. This endpoint authenticates the token, records the full
raw body, and writes NOTHING to daily_logs. The parser (§5.3-§5.4) is written in
Phase 4 against the payloads this collects, because the first real payload is the
spec -- not the sketch in §5.2.
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import case, func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from .. import clock
from ..config import get_settings
from ..db import get_session
from ..deps import bearer_token, resolve_ingest_token
from ..models import DailyLog, DailyMetric, IngestEvent, utcnow
from ..services.healthexport import (
    DayValues,
    MetricValue,
    PayloadError,
    parse_payload,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["ingest"])

#: Health Auto Export payloads are tens of KB. Anything far beyond that is not a
#: phone, and raw_payload goes straight into SQLite.
MAX_INGEST_BYTES = 5_000_000

#: Bodies from unauthenticated callers are truncated before storage -- enough to
#: recognise a misconfigured Shortcut, not an open write endpoint.
AUTH_ERROR_PAYLOAD_CHARS = 2_000

STATUS_OK = "ok"
STATUS_AUTH_ERROR = "auth_error"
STATUS_PARSE_ERROR = "parse_error"
STATUS_VALIDATION_ERROR = "validation_error"

SOURCE_INGEST = "ingest"
SOURCE_MANUAL = "manual"


async def upsert_daily_log(
    db: AsyncSession, user_id: int, day: DayValues, *, source: str = SOURCE_INGEST
) -> None:
    """Idempotent on (user_id, date), and never destructive.

    The COALESCE is mandatory, not stylistic. Partial payloads are routine -- a
    weight arrives whenever the scale syncs and Yazio has not. A naive
    `SET calories = excluded.calories` writes NULL over a complete calorie
    figure, the day drops out of n_complete, the week silently falls to 'low'
    confidence, and it vanishes from the TDEE average with nothing reporting it.

    The CASE arms add the second half: a value a human typed in the UI is never
    overwritten by a later ingest for that same field.
    """
    now = utcnow()
    stmt = sqlite_insert(DailyLog).values(
        user_id=user_id,
        date=day.date,
        weight_kg=day.weight_kg,
        calories=day.calories,
        weight_source=source if day.weight_kg is not None else None,
        calories_source=source if day.calories is not None else None,
        created_at=now,
        updated_at=now,
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[DailyLog.user_id, DailyLog.date],
            set_={
                "weight_kg": case(
                    (DailyLog.weight_source == SOURCE_MANUAL, DailyLog.weight_kg),
                    else_=func.coalesce(stmt.excluded.weight_kg, DailyLog.weight_kg),
                ),
                "calories": case(
                    (DailyLog.calories_source == SOURCE_MANUAL, DailyLog.calories),
                    else_=func.coalesce(stmt.excluded.calories, DailyLog.calories),
                ),
                "weight_source": case(
                    (DailyLog.weight_source == SOURCE_MANUAL, DailyLog.weight_source),
                    (
                        stmt.excluded.weight_kg.is_not(None),
                        stmt.excluded.weight_source,
                    ),
                    else_=DailyLog.weight_source,
                ),
                "calories_source": case(
                    (
                        DailyLog.calories_source == SOURCE_MANUAL,
                        DailyLog.calories_source,
                    ),
                    (
                        stmt.excluded.calories.is_not(None),
                        stmt.excluded.calories_source,
                    ),
                    else_=DailyLog.calories_source,
                ),
                "updated_at": stmt.excluded.updated_at,
            },
        )
    )


async def upsert_daily_metric(
    db: AsyncSession, user_id: int, value: MetricValue, *, source: str = SOURCE_INGEST
) -> None:
    """Idempotent on (user_id, date, metric), and manual edits still win.

    No COALESCE here, unlike `upsert_daily_log`: a row exists only when a value
    was parsed, so there is no partial-payload case to defend against. The
    manual guard is kept anyway -- nothing writes these by hand yet, and an
    ingest that quietly overwrites a correction once something does would be
    found months later, if at all.
    """
    now = utcnow()
    stmt = sqlite_insert(DailyMetric).values(
        user_id=user_id,
        date=value.date,
        metric=value.metric,
        value=value.value,
        unit=value.unit,
        source=source,
        created_at=now,
        updated_at=now,
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[DailyMetric.user_id, DailyMetric.date, DailyMetric.metric],
            set_={
                "value": case(
                    (DailyMetric.source == SOURCE_MANUAL, DailyMetric.value),
                    else_=stmt.excluded.value,
                ),
                "unit": case(
                    (DailyMetric.source == SOURCE_MANUAL, DailyMetric.unit),
                    else_=stmt.excluded.unit,
                ),
                "source": case(
                    (DailyMetric.source == SOURCE_MANUAL, DailyMetric.source),
                    else_=stmt.excluded.source,
                ),
                "updated_at": stmt.excluded.updated_at,
            },
        )
    )


async def record_event(
    db: AsyncSession,
    *,
    user_id: int | None,
    status: str,
    http_status: int,
    payload_bytes: int,
    raw_payload: str | None = None,
    parse_error: str | None = None,
    dates_written: str | None = None,
) -> IngestEvent:
    event = IngestEvent(
        user_id=user_id,
        received_at=utcnow(),
        status=status,
        http_status=http_status,
        payload_bytes=payload_bytes,
        raw_payload=raw_payload,
        parse_error=parse_error,
        dates_written=dates_written,
    )
    db.add(event)
    return event


async def prune_raw_payloads(db: AsyncSession, user_id: int, keep: int) -> int:
    """Retain the last `keep` successful payloads per user, plus every payload
    whose status is not ok (§5.2).

    Clears `raw_payload` rather than deleting the row: the event history is what
    feeds the staleness banner in §5.5, and it costs almost nothing to keep.
    """
    keepers = (
        select(IngestEvent.id)
        .where(IngestEvent.user_id == user_id, IngestEvent.status == STATUS_OK)
        # id breaks ties: two payloads inside the same clock tick would
        # otherwise make "the newest `keep`" ambiguous.
        .order_by(IngestEvent.received_at.desc(), IngestEvent.id.desc())
        .limit(keep)
    )
    stale = await db.scalars(
        select(IngestEvent).where(
            IngestEvent.user_id == user_id,
            IngestEvent.status == STATUS_OK,
            IngestEvent.raw_payload.is_not(None),
            IngestEvent.id.not_in(keepers),
        )
    )
    pruned = 0
    for event in stale:
        event.raw_payload = None
        pruned += 1
    return pruned


async def _read_capped(request: Request) -> tuple[bytes, int]:
    """The body, but never more of it in memory than would be accepted.

    Returns what was read and how large it is known to be; past the limit the
    rest is left unread.
    """
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_INGEST_BYTES:
        return b"", int(declared)
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_INGEST_BYTES:
            return b"", len(body)
    return bytes(body), len(body)


@router.post("/api/ingest")
async def ingest(request: Request, db: AsyncSession = Depends(get_session)) -> dict:
    body, size = await _read_capped(request)

    if size > MAX_INGEST_BYTES:
        await record_event(
            db,
            user_id=None,
            status=STATUS_VALIDATION_ERROR,
            http_status=413,
            payload_bytes=size,
            parse_error=f"payload of {size} bytes exceeds {MAX_INGEST_BYTES}",
        )
        await db.commit()
        raise HTTPException(status_code=413, detail="payload too large")

    raw = body.decode("utf-8", errors="replace")
    token = await resolve_ingest_token(db, bearer_token(request.headers.get("authorization")))

    if token is None:
        # user_id stays null -- this is the row that tells you a phone is still
        # pushing with a token you revoked.
        await record_event(
            db,
            user_id=None,
            status=STATUS_AUTH_ERROR,
            http_status=401,
            payload_bytes=size,
            raw_payload=raw[:AUTH_ERROR_PAYLOAD_CHARS],
        )
        await db.commit()
        raise HTTPException(status_code=401, detail="invalid or revoked token")

    token.last_used_at = utcnow()
    settings = get_settings()

    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        # ValueError covers JSONDecodeError and a number too long to parse;
        # RecursionError is a body nested deeper than any phone would send.
        await record_event(
            db,
            user_id=token.user_id,
            status=STATUS_PARSE_ERROR,
            http_status=400,
            payload_bytes=size,
            raw_payload=raw,
            parse_error=f"body is not valid JSON: {exc}",
        )
        await db.commit()
        raise HTTPException(status_code=400, detail="body is not valid JSON")

    today = clock.today()
    try:
        result = parse_payload(
            payload, today=today, rollover_hour=settings.day_rollover_hour
        )
    except Exception as exc:
        # Log first, parse second (§5.2) has to hold for a parser bug as well: a
        # 500 leaves no event, so the phone fails daily with nothing to look at.
        if isinstance(exc, PayloadError):
            reason = str(exc)
        else:
            logger.exception("ingest parser failed")
            reason = f"the parser could not handle this body ({type(exc).__name__})"
        await record_event(
            db,
            user_id=token.user_id,
            status=STATUS_PARSE_ERROR,
            http_status=400,
            payload_bytes=size,
            raw_payload=raw,
            parse_error=reason,
        )
        await db.commit()
        raise HTTPException(status_code=400, detail=reason)

    for day in result.days:
        await upsert_daily_log(db, token.user_id, day)
    for value in result.metrics:
        await upsert_daily_metric(db, token.user_id, value)

    written = [d.date.isoformat() for d in result.days]
    # Counted separately: these dates did not touch daily_logs, and the
    # staleness banner reads dates_written to mean "a day the maths can use".
    metrics_written = sorted({v.metric for v in result.metrics})
    # Keyed on rejections, not on whether anything was written. A push that
    # found nothing new in Health is a quiet run, not a failure -- and calling
    # it one would leave the staleness banner unable to tell silence from
    # breakage, since it reads the last SUCCESSFUL ingest.
    status = STATUS_VALIDATION_ERROR if result.errors else STATUS_OK

    # Warnings are recorded but never change the status: a working ingest must
    # not look broken, and the staleness banner reads the last SUCCESSFUL push.
    notes = list(result.errors) + [f"warning: {w}" for w in result.warnings]

    await record_event(
        db,
        user_id=token.user_id,
        status=status,
        http_status=200,
        payload_bytes=size,
        raw_payload=raw,
        parse_error="; ".join(notes) or None,
        dates_written=json.dumps(written),
    )
    await db.flush()
    await prune_raw_payloads(db, token.user_id, settings.ingest_raw_retention)
    await db.commit()

    return {
        "status": "received",
        "days_written": len(written),
        "dates": written,
        "metrics_written": len(result.metrics),
        "metrics": metrics_written,
        "errors": result.errors,
        "warnings": result.warnings,
    }
