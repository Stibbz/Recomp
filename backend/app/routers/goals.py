"""Goals and checkpoints (BUILD_SPEC §7).

The checkpoints are the goal's real content. §3.5's line is interpolated
*through* them, so the weekly rate is an output of what the user set rather than
a constant anyone had to pick -- which is why there is no rate field here to
edit.
"""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..db import get_session
from ..deps import current_user
from ..models import Checkpoint, Goal, ProgressEntry, User, utcnow
from ..schemas import (
    CheckpointIn,
    CheckpointOut,
    CheckpointPatch,
    GoalIn,
    GoalOut,
    GoalPatch,
    SegmentOut,
    check_goal_span,
)
from ..services.goalline import build_anchors, segments

router = APIRouter(tags=["goals"])

#: The columns a PATCH may clear with an explicit null. Every other column is
#: NOT NULL, where a null can only mean "leave it alone".
CLEARABLE = frozenset({"name", "notes", "start_bodyfat_pct", "target_bodyfat_pct"})


async def _active(db: AsyncSession, user: User) -> Goal | None:
    return await db.scalar(
        select(Goal)
        .where(Goal.user_id == user.id, Goal.is_active.is_(True))
        .options(selectinload(Goal.checkpoints))
    )


def _is_repeat(goal: Goal | None, body: GoalIn) -> bool:
    """Whether `body` is the goal that is already running, sent a second time."""
    if goal is None:
        return False
    fields = body.model_dump(exclude={"checkpoints"})
    if any(getattr(goal, name) != value for name, value in fields.items()):
        return False
    return _ladder(goal.checkpoints) == _ladder(body.checkpoints or [])


def _ladder(rows) -> list[tuple]:
    return sorted(
        (
            r.week_number,
            r.is_major,
            r.target_weight_kg,
            r.target_bodyfat_pct,
            r.visual_goal_text,
        )
        for r in rows
    )


async def _replace_ladder(
    db: AsyncSession, user: User, goal: Goal, wanted: list[CheckpointIn]
) -> None:
    """Make the goal's checkpoints exactly `wanted`, reusing rows by week."""
    existing = {c.week_number: c for c in goal.checkpoints}
    weeks = {item.week_number for item in wanted}
    for week, row in existing.items():
        if week not in weeks:
            await db.delete(row)
    for item in wanted:
        row = existing.get(item.week_number)
        if row is None:
            db.add(Checkpoint(user_id=user.id, goal_id=goal.id, **item.model_dump()))
        else:
            for field, value in item.model_dump().items():
                setattr(row, field, value)


def _serialise(goal: Goal) -> GoalOut:
    out = GoalOut.model_validate(goal)
    checkpoints = sorted(goal.checkpoints, key=lambda c: c.week_number)
    out.checkpoints = [CheckpointOut.model_validate(c) for c in checkpoints]
    anchors = build_anchors(
        start_weight_kg=goal.start_weight_kg,
        start_date=goal.start_date,
        target_weight_kg=goal.target_weight_kg,
        target_date=goal.target_date,
        checkpoints=[(c.week_number, c.target_weight_kg) for c in checkpoints],
    )
    out.segments = [SegmentOut(**asdict(s)) for s in segments(anchors)]
    return out


async def _load_goal(db: AsyncSession, user: User, goal_id: int) -> Goal:
    goal = await db.scalar(
        select(Goal)
        .where(Goal.id == goal_id, Goal.user_id == user.id)
        .options(selectinload(Goal.checkpoints))
        # The session does not expire on commit, so without this a goal already
        # in the identity map comes back with the checkpoint collection it had
        # before the write -- a bulk create would answer with an empty list.
        .execution_options(populate_existing=True)
    )
    # 404 rather than 403, as everywhere else: never confirm that someone else's
    # goal id exists.
    if goal is None:
        raise HTTPException(status_code=404, detail="no such goal")
    return goal


async def _load_checkpoint(
    db: AsyncSession, user: User, checkpoint_id: int
) -> Checkpoint:
    row = await db.scalar(
        select(Checkpoint).where(
            Checkpoint.id == checkpoint_id, Checkpoint.user_id == user.id
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="no such checkpoint")
    return row


@router.get("/api/goals", response_model=list[GoalOut])
async def list_goals(
    user: User = Depends(current_user), db: AsyncSession = Depends(get_session)
) -> list[GoalOut]:
    rows = await db.scalars(
        select(Goal)
        .where(Goal.user_id == user.id)
        .options(selectinload(Goal.checkpoints))
        .order_by(Goal.is_active.desc(), Goal.start_date.desc())
    )
    return [_serialise(g) for g in rows]


@router.post("/api/goals", response_model=GoalOut, status_code=status.HTTP_201_CREATED)
async def create_goal(
    body: GoalIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> GoalOut:
    """Deactivates the previous goal rather than deleting it: the old line and
    its checkpoints are history worth keeping, and `ux_goals_one_active` would
    reject a second active row anyway.

    Sending the same goal twice answers with the first one. A double tap, or a
    retry after the reply got lost, must not leave a duplicate in the history.
    """
    previous = await _active(db, user)
    if _is_repeat(previous, body):
        return _serialise(await _load_goal(db, user, previous.id))
    if previous is not None:
        previous.is_active = False
        previous.ended_at = utcnow()
        # Flush before the insert or the partial unique index sees two active
        # rows at once.
        await db.flush()

    goal = Goal(user_id=user.id, **body.model_dump(exclude={"checkpoints"}))
    db.add(goal)
    try:
        await db.flush()
    except IntegrityError:
        # Two at the same moment: the partial unique index let one through.
        await db.rollback()
        await db.refresh(user)
        winner = await _active(db, user)
        if _is_repeat(winner, body):
            return _serialise(await _load_goal(db, user, winner.id))
        raise HTTPException(status_code=409, detail="another goal was just started")
    for item in body.checkpoints or []:
        db.add(Checkpoint(user_id=user.id, goal_id=goal.id, **item.model_dump()))
    await db.commit()
    return _serialise(await _load_goal(db, user, goal.id))


@router.patch("/api/goals/{goal_id}", response_model=GoalOut)
async def update_goal(
    goal_id: int,
    patch: GoalPatch,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> GoalOut:
    goal = await _load_goal(db, user, goal_id)
    fields = patch.model_dump(exclude_unset=True, exclude={"checkpoints"})

    # Checked before anything is touched, on the dates as they would end up.
    start = fields.get("start_date") or goal.start_date
    target = fields.get("target_date") or goal.target_date
    if (start, target) != (goal.start_date, goal.target_date):
        try:
            check_goal_span(start, target)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    reactivating = fields.get("is_active") is True and not goal.is_active
    if reactivating:
        other = await db.scalar(
            select(Goal).where(
                Goal.user_id == user.id, Goal.is_active.is_(True), Goal.id != goal.id
            )
        )
        if other is not None:
            other.is_active = False
            other.ended_at = utcnow()
            await db.flush()
        goal.ended_at = None
    elif fields.get("is_active") is False and goal.is_active:
        goal.ended_at = utcnow()

    for field, value in fields.items():
        if value is not None or field in CLEARABLE:
            setattr(goal, field, value)

    if patch.checkpoints is not None:
        await _replace_ladder(db, user, goal, patch.checkpoints)

    await db.commit()
    return _serialise(await _load_goal(db, user, goal.id))


@router.delete("/api/goals/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_goal(
    goal_id: int,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> None:
    """Start over: drop the plan, keep every measurement.

    A goal is only a plan -- cheap to retype, and nothing about it is a record
    of anything that happened. The weigh-ins, the calorie logs and the switches
    on the Data tab all survive untouched, which is what makes rebuilding the
    same goal from the same start date give the same line back.

    Progress entries survive too, detached rather than deleted: an entry is a
    measurement of a body on a date, and it does not stop being true because
    the plan it was filed under is gone.
    """
    goal = await _load_goal(db, user, goal_id)

    await db.execute(
        update(ProgressEntry)
        .where(ProgressEntry.goal_id == goal.id, ProgressEntry.user_id == user.id)
        .values(goal_id=None)
    )
    # Checkpoints go with it, by cascade on both the ORM and the FK.
    await db.delete(goal)
    await db.commit()


@router.get("/api/goals/{goal_id}/checkpoints", response_model=list[CheckpointOut])
async def list_checkpoints(
    goal_id: int,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> list[Checkpoint]:
    goal = await _load_goal(db, user, goal_id)
    return sorted(goal.checkpoints, key=lambda c: c.week_number)


@router.post(
    "/api/goals/{goal_id}/checkpoints",
    response_model=list[CheckpointOut],
    status_code=status.HTTP_201_CREATED,
)
async def create_checkpoints(
    goal_id: int,
    body: list[CheckpointIn],
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> list[Checkpoint]:
    """Bulk, because goal setup writes the whole ladder in one go.

    An existing week is updated rather than rejected: the setup form is the same
    form as the editor, so posting it twice must not 409.
    """
    goal = await _load_goal(db, user, goal_id)
    existing = {c.week_number: c for c in goal.checkpoints}

    weeks = [c.week_number for c in body]
    if len(set(weeks)) != len(weeks):
        raise HTTPException(status_code=422, detail="duplicate week_number in request")

    for item in body:
        row = existing.get(item.week_number)
        if row is None:
            row = Checkpoint(
                user_id=user.id, goal_id=goal.id, **item.model_dump()
            )
            db.add(row)
            existing[item.week_number] = row
        else:
            for field, value in item.model_dump().items():
                setattr(row, field, value)

    await db.commit()
    goal = await _load_goal(db, user, goal_id)
    return sorted(goal.checkpoints, key=lambda c: c.week_number)


@router.patch("/api/checkpoints/{checkpoint_id}", response_model=CheckpointOut)
async def update_checkpoint(
    checkpoint_id: int,
    patch: CheckpointPatch,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> Checkpoint:
    row = await _load_checkpoint(db, user, checkpoint_id)
    fields = patch.model_dump(exclude_unset=True)

    week = fields.get("week_number")
    if week is not None and week != row.week_number:
        clash = await db.scalar(
            select(Checkpoint).where(
                Checkpoint.goal_id == row.goal_id, Checkpoint.week_number == week
            )
        )
        if clash is not None:
            raise HTTPException(
                status_code=409, detail="a checkpoint already sits at that week"
            )

    # Unlike a goal patch, an explicit null clears: dropping the target weight is
    # how a checkpoint becomes a visual-only milestone, and it must stop
    # anchoring the goal line when it does.
    for field, value in fields.items():
        setattr(row, field, value)

    await db.commit()
    await db.refresh(row)
    return row


@router.delete(
    "/api/checkpoints/{checkpoint_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_checkpoint(
    checkpoint_id: int,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> None:
    row = await _load_checkpoint(db, user, checkpoint_id)
    await db.delete(row)
    await db.commit()
