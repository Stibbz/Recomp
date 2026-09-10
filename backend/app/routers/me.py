"""Identity, preferences and ingest tokens (BUILD_SPEC §7).

Every route resolves the user from the Authentik header. None accepts a
`user_id` parameter -- there is no way to ask for someone else's data.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_session
from ..deps import current_user, ensure_sandbox, hash_token, real_user
from ..models import Goal, IngestEvent, IngestToken, User, utcnow
from ..schemas import (
    IngestEventOut,
    IngestStatusOut,
    MeOut,
    MePatch,
    SandboxToggle,
    TokenCreate,
    TokenCreated,
    TokenOut,
)

router = APIRouter(prefix="/api/me", tags=["me"])

RECENT_EVENT_LIMIT = 10


async def _active_goal(db: AsyncSession, user: User) -> Goal | None:
    return await db.scalar(
        select(Goal).where(Goal.user_id == user.id, Goal.is_active.is_(True))
    )


@router.get("", response_model=MeOut)
async def read_me(
    user: User = Depends(current_user), db: AsyncSession = Depends(get_session)
) -> MeOut:
    out = MeOut.model_validate(user)
    goal = await _active_goal(db, user)
    if goal is not None:
        out.active_goal = goal
    out.sandbox_available = get_settings().sandbox_enabled
    # Read off the row that was actually served, not the flag: `current_user`
    # can refuse the substitution, and the banner has to follow the data.
    out.sandbox_active = user.sandbox_of_user_id is not None
    return out


@router.patch("", response_model=MeOut)
async def update_me(
    patch: MePatch,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> MeOut:
    for field, value in patch.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(user, field, value)
    await db.commit()
    await db.refresh(user)
    return MeOut.model_validate(user)


@router.get("/tokens", response_model=list[TokenOut])
async def list_tokens(
    user: User = Depends(real_user), db: AsyncSession = Depends(get_session)
) -> list[IngestToken]:
    rows = await db.scalars(
        select(IngestToken)
        .where(IngestToken.user_id == user.id)
        .order_by(IngestToken.id.desc())
    )
    return list(rows)


@router.post("/tokens", response_model=TokenCreated, status_code=status.HTTP_201_CREATED)
async def create_token(
    body: TokenCreate,
    user: User = Depends(real_user),
    db: AsyncSession = Depends(get_session),
) -> TokenCreated:
    """The raw token is returned here and never again -- only its hash is kept."""
    raw = secrets.token_urlsafe(32)
    row = IngestToken(user_id=user.id, token_hash=hash_token(raw), label=body.label)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return TokenCreated(**TokenOut.model_validate(row).model_dump(), token=raw)


@router.delete("/tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_token(
    token_id: int,
    user: User = Depends(real_user),
    db: AsyncSession = Depends(get_session),
) -> None:
    row = await db.scalar(
        select(IngestToken).where(
            IngestToken.id == token_id, IngestToken.user_id == user.id
        )
    )
    # 404 rather than 403: never confirm that someone else's token id exists.
    if row is None:
        raise HTTPException(status_code=404, detail="no such token")
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        await db.commit()


@router.get("/ingest-status", response_model=IngestStatusOut)
async def ingest_status(
    user: User = Depends(real_user), db: AsyncSession = Depends(get_session)
) -> IngestStatusOut:
    """Feeds the staleness banner (§5.5).

    Health Auto Export's successor fires and forgets just the same: without this,
    an expired token or a phone left in airplane mode is invisible for weeks
    while the TDEE numbers quietly rot.
    """
    settings = get_settings()

    last_success = await db.scalar(
        select(IngestEvent.received_at)
        .where(IngestEvent.user_id == user.id, IngestEvent.status == "ok")
        .order_by(IngestEvent.received_at.desc())
        .limit(1)
    )
    events = await db.scalars(
        select(IngestEvent)
        .where(IngestEvent.user_id == user.id)
        .order_by(IngestEvent.id.desc())
        .limit(RECENT_EVENT_LIMIT)
    )
    tokens = await db.scalars(
        select(IngestToken)
        .where(IngestToken.user_id == user.id)
        .order_by(IngestToken.id.desc())
    )

    hours = None
    if last_success is not None:
        moment = last_success
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        hours = (datetime.now(timezone.utc) - moment).total_seconds() / 3600

    return IngestStatusOut(
        last_success_at=last_success,
        hours_since_success=hours,
        stale=hours is None or hours > settings.ingest_stale_after_hours,
        stale_after_hours=settings.ingest_stale_after_hours,
        tokens=[TokenOut.model_validate(t) for t in tokens],
        recent_events=[IngestEventOut.model_validate(e) for e in events],
    )


@router.post("/sandbox", response_model=MeOut)
async def toggle_sandbox(
    body: SandboxToggle,
    user: User = Depends(real_user),
    db: AsyncSession = Depends(get_session),
) -> MeOut:
    """Switch the whole app between the real dataset and the test one.

    Depends on `real_user`, never `current_user`: this is the control for the
    switch, so it has to keep working -- and keep writing to the real row --
    while the switch is thrown. A toggle you can only reach from the side you
    are already on cannot be turned off.

    A development aid, behind SANDBOX_ENABLED. The test dataset itself is
    seeded once, out of band; there is nothing here that builds or destroys it,
    because there is nothing about it worth a second button.
    """
    if not get_settings().sandbox_enabled:
        # 404, not 403: with the gate closed the route does not exist.
        raise HTTPException(status_code=404, detail="not found")

    if body.enabled:
        await ensure_sandbox(db, user)
    user.sandbox_active = body.enabled
    await db.commit()

    served = await current_user(user, db)
    out = MeOut.model_validate(served)
    goal = await _active_goal(db, served)
    if goal is not None:
        out.active_goal = goal
    out.sandbox_available = True
    out.sandbox_active = served.sandbox_of_user_id is not None
    return out


