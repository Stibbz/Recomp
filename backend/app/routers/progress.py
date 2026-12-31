"""Progress entries and photos (BUILD_SPEC §6, §7).

An entry is a measurement of a body on a date, plus up to one photo per angle.
It is deliberately not a `daily_log`: the daily rows are a machine feed the phone
overwrites nightly, while these are typed by hand and never touched by ingest.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..config import get_settings
from ..db import get_session
from ..deps import current_user
from ..models import Goal, Photo, ProgressEntry, User, utcnow
from ..schemas import (
    PhotoOut,
    ProgressEntryIn,
    ProgressEntryOut,
    ProgressEntryPatch,
)
from ..services import photostore

router = APIRouter(tags=["progress"])


def _photo_root() -> Path:
    return Path(get_settings().photo_root)


def _serialise(entry: ProgressEntry) -> ProgressEntryOut:
    out = ProgressEntryOut.model_validate(entry)
    out.photos = [
        PhotoOut.model_validate(p)
        for p in sorted(
            entry.photos,
            key=lambda p: (
                photostore.ANGLES.index(p.angle)
                if p.angle in photostore.ANGLES
                else len(photostore.ANGLES)
            ),
        )
    ]
    return out


async def _load_entry(
    db: AsyncSession, user: User, entry_id: int
) -> ProgressEntry:
    entry = await db.scalar(
        select(ProgressEntry)
        .where(ProgressEntry.id == entry_id, ProgressEntry.user_id == user.id)
        .options(selectinload(ProgressEntry.photos))
        # Same reason as the goal loader: the session does not expire on commit,
        # so a just-uploaded photo would otherwise be missing from the response.
        .execution_options(populate_existing=True)
    )
    # 404 rather than 403, as everywhere else: never confirm that someone else's
    # entry id exists.
    if entry is None:
        raise HTTPException(status_code=404, detail="no such entry")
    return entry


@router.get("/api/progress", response_model=list[ProgressEntryOut])
async def list_entries(
    user: User = Depends(current_user), db: AsyncSession = Depends(get_session)
) -> list[ProgressEntryOut]:
    rows = await db.scalars(
        select(ProgressEntry)
        .where(ProgressEntry.user_id == user.id)
        .options(selectinload(ProgressEntry.photos))
        .order_by(ProgressEntry.date.desc())
    )
    return [_serialise(e) for e in rows]


@router.post(
    "/api/progress",
    response_model=ProgressEntryOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_entry(
    body: ProgressEntryIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> ProgressEntryOut:
    """Upserts on the date rather than 409ing.

    `uq_progress_entries_user_id` allows one entry per day, and the add form is
    the same form as the editor -- someone who took the front photo this morning
    and the side one this evening is filling in the same entry, not colliding
    with it.
    """
    merged = await _merge_into_existing(db, user, body)
    if merged is not None:
        return merged

    active = await db.scalar(
        select(Goal).where(Goal.user_id == user.id, Goal.is_active.is_(True))
    )
    entry = ProgressEntry(
        user_id=user.id,
        # Filed under whichever goal is running, so a later goal change leaves
        # the history attributed to the plan it was taken under. Null is fine --
        # deleting a goal detaches its entries rather than removing them.
        goal_id=active.id if active is not None else None,
        **body.model_dump(),
    )
    db.add(entry)
    try:
        await db.commit()
    except IntegrityError:
        # A double tap: the other request made this day's entry first.
        await db.rollback()
        await db.refresh(user)
        merged = await _merge_into_existing(db, user, body)
        if merged is None:
            raise
        return merged
    return _serialise(await _load_entry(db, user, entry.id))


async def _merge_into_existing(
    db: AsyncSession, user: User, body: ProgressEntryIn
) -> ProgressEntryOut | None:
    existing = await db.scalar(
        select(ProgressEntry).where(
            ProgressEntry.user_id == user.id, ProgressEntry.date == body.date
        )
    )
    if existing is None:
        return None
    # Only what was filled in. A blank field on a second check-in of the day
    # means "not measured this time", and used to erase the morning's figure.
    # Clearing one is what PATCH is for.
    for field, value in body.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(existing, field, value)
    await db.commit()
    return _serialise(await _load_entry(db, user, existing.id))


@router.patch("/api/progress/{entry_id}", response_model=ProgressEntryOut)
async def update_entry(
    entry_id: int,
    patch: ProgressEntryPatch,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> ProgressEntryOut:
    entry = await _load_entry(db, user, entry_id)
    fields = patch.model_dump(exclude_unset=True, exclude={"if_updated_at"})

    if patch.if_updated_at is not None and patch.if_updated_at != entry.updated_at:
        raise HTTPException(status_code=409, detail="changed elsewhere")

    new_date = fields.get("date")
    if new_date is not None and new_date != entry.date:
        clash = await db.scalar(
            select(ProgressEntry).where(
                ProgressEntry.user_id == user.id,
                ProgressEntry.date == new_date,
                ProgressEntry.id != entry.id,
            )
        )
        if clash is not None:
            raise HTTPException(
                status_code=409, detail="an entry already exists on that date"
            )
    elif "date" in fields and new_date is None:
        # An entry without a date is not a measurement of anything.
        raise HTTPException(status_code=422, detail="date cannot be cleared")

    for field, value in fields.items():
        setattr(entry, field, value)

    await db.commit()
    return _serialise(await _load_entry(db, user, entry.id))


@router.delete("/api/progress/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_entry(
    entry_id: int,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> None:
    """The rows cascade; the files do not. Unlink them in the same request (§6.2)
    or the disk keeps every photo the app has forgotten about."""
    entry = await _load_entry(db, user, entry_id)
    paths = [p.file_path for p in entry.photos]

    await db.delete(entry)
    await db.commit()

    root = _photo_root()
    for rel in paths:
        photostore.unlink(root, rel)


@router.post(
    "/api/progress/{entry_id}/photos",
    response_model=PhotoOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_photo(
    entry_id: int,
    angle: str = Form(...),
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> PhotoOut:
    """One photo per angle per entry; re-uploading replaces.

    Replacement rather than a second row is what makes the compare view work:
    "the front photo from week 4" has to name exactly one image.
    """
    if angle not in photostore.ANGLES:
        raise HTTPException(
            status_code=422,
            detail=f"angle must be one of {', '.join(photostore.ANGLES)}",
        )

    entry = await _load_entry(db, user, entry_id)

    try:
        # One byte past the limit is enough to refuse it. Decoding takes a second
        # of CPU, so it runs off the event loop: everyone else keeps being served.
        raw = await file.read(photostore.MAX_UPLOAD_BYTES + 1)
        processed = await run_in_threadpool(photostore.process, raw)
    except photostore.ImageRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    rel = photostore.relative_path(user.id, entry.id, angle)
    # Written before the row is committed: a file with no row is invisible
    # clutter, whereas a row with no file is a broken image in the UI.
    photostore.write(_photo_root(), rel, processed.data)

    row = next((p for p in entry.photos if p.angle == angle), None)
    if row is None:
        row = Photo(progress_entry_id=entry.id, angle=angle, file_path=rel)
        db.add(row)
    row.file_path = rel
    row.width = processed.width
    row.height = processed.height
    row.bytes = len(processed.data)
    # Replacing keeps the id, and the image is cached for a day. The screens put
    # this in the address, so a new photo is a new address.
    row.created_at = utcnow()

    await db.commit()
    await db.refresh(row)
    return PhotoOut.model_validate(row)


async def _load_photo(db: AsyncSession, user: User, photo_id: int) -> Photo:
    row = await db.scalar(
        select(Photo)
        .join(ProgressEntry, Photo.progress_entry_id == ProgressEntry.id)
        # Ownership is part of the query, not a separate `if` a later refactor
        # can drop (§6.2).
        .where(Photo.id == photo_id, ProgressEntry.user_id == user.id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="no such photo")
    return row


@router.get("/api/photos/{photo_id}")
async def get_photo(
    photo_id: int,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> FileResponse:
    """Never `StaticFiles`.

    The layout is `<user_id>/<entry_id>/<angle>.jpg`, so mounting the directory
    would make every photo readable by any authenticated user who can increment
    two integers.
    """
    row = await _load_photo(db, user, photo_id)
    path = _photo_root() / row.file_path
    if not path.is_file():
        raise HTTPException(status_code=404, detail="no such photo")
    return FileResponse(
        path,
        media_type="image/jpeg",
        # Private, because a shared cache in front of this would serve one
        # person's photo to the other.
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.delete("/api/photos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_photo(
    photo_id: int,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> None:
    row = await _load_photo(db, user, photo_id)
    rel = row.file_path
    await db.delete(row)
    await db.commit()
    photostore.unlink(_photo_root(), rel)
