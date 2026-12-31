from __future__ import annotations

import hashlib

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import get_session
from .models import IngestToken, User


def hash_token(raw_token: str) -> str:
    """Plain SHA-256 is correct here and bcrypt/argon2 would be wrong: the token
    is 256 bits of CSPRNG output, so there is no dictionary to attack, and a slow
    KDF on every ingest request buys nothing while making the endpoint trivially
    DoS-able."""
    return hashlib.sha256(raw_token.encode()).hexdigest()


def bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


async def resolve_ingest_token(
    db: AsyncSession, raw_token: str | None
) -> IngestToken | None:
    """Returns the live token row, or None if absent or revoked.

    Deliberately does not raise: the ingest endpoint has to record an
    `auth_error` event before returning 401, and it needs the request body to do
    that.
    """
    if not raw_token:
        return None
    row = await db.scalar(
        select(IngestToken).where(IngestToken.token_hash == hash_token(raw_token))
    )
    if row is None or row.revoked_at is not None:
        return None
    return row


#: Suffix for the shadow row's identity key. `#` cannot appear in an Authentik
#: username, so no forward-auth header can ever resolve to a sandbox account.
SANDBOX_SUFFIX = "#sandbox"


async def real_user(
    request: Request, db: AsyncSession = Depends(get_session)
) -> User:
    """Identity from the Authentik forward-auth header.

    The header is trusted only because Traefik strips any client-supplied
    X-authentik-* before forward-auth runs, and the container publishes no port.
    With TRUST_AUTH_HEADERS false the app refuses to start without a dev user, so
    this can never silently fall back to an unauthenticated identity.

    Users are auto-provisioned. This sits behind an SSO wall that has already
    decided who may enter; a manual create step would be pure friction and a
    source of "why does it 500 for my wife".

    This is the *real* account, always. Routes that describe the phone rather
    than the data -- ingest tokens, the staleness banner -- depend on this
    directly, because ingest writes real rows whatever the sandbox toggle says.
    """
    settings = get_settings()
    if settings.trust_auth_headers:
        username = request.headers.get(settings.authentik_username_header)
        email = request.headers.get(settings.authentik_email_header)
    else:
        username, email = settings.dev_username, None

    if not username:
        raise HTTPException(status_code=401, detail="unauthenticated")

    # The shadow row's identity key is the real one plus SANDBOX_SUFFIX, so a
    # username carrying `#` would resolve a lookup straight onto a test dataset
    # -- or collide with one on auto-provision. Authentik does not issue such a
    # username and Traefik strips client-supplied headers, so this cannot
    # happen; refusing is how it stays that way rather than something two
    # separate assumptions hold up.
    if "#" in username:
        raise HTTPException(status_code=401, detail="unauthenticated")

    user = await db.scalar(select(User).where(User.authentik_username == username))
    if user is None:
        return await _provision(db, username, email)
    if user.email is None and email and not await _email_taken(db, email):
        # Email is informational; the username is the identity key. Only fill it
        # in, never chase changes -- the column is unique and a swap between two
        # accounts would otherwise 500.
        user.email = email
        await db.commit()
        await db.refresh(user)
    return user


async def _email_taken(db: AsyncSession, email: str) -> bool:
    return await db.scalar(select(User.id).where(User.email == email)) is not None


async def _provision(db: AsyncSession, username: str, email: str | None) -> User:
    """First sight of a username.

    The app opens with eight requests at once, so a first login races itself:
    whoever loses the insert reads the winner's row. An address another account
    already holds is left out, because the column is unique and refusing to let
    someone in over an informational field would lock them out for good.
    """
    if email and await _email_taken(db, email):
        email = None
    user = User(authentik_username=username, email=email)
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        user = await db.scalar(
            select(User).where(User.authentik_username == username)
        )
        if user is None:
            raise
        return user
    await db.refresh(user)
    return user


async def get_sandbox(db: AsyncSession, owner: User) -> User | None:
    return await db.scalar(select(User).where(User.sandbox_of_user_id == owner.id))


async def ensure_sandbox(db: AsyncSession, owner: User) -> User:
    """The shadow row, created on demand.

    Preferences are copied rather than shared: the sandbox is meant to be
    indistinguishable from the real account on screen, and a theme that flips
    when you toggle datasets would be a distraction, not a signal. The banner is
    what says which one you are looking at.
    """
    shadow = await get_sandbox(db, owner)
    if shadow is None:
        shadow = User(
            authentik_username=f"{owner.authentik_username}{SANDBOX_SUFFIX}",
            display_name=owner.display_name,
            theme_pref=owner.theme_pref,
            show_bodyfat=owner.show_bodyfat,
            sandbox_of_user_id=owner.id,
        )
        db.add(shadow)
        try:
            await db.commit()
        except IntegrityError:
            # Another of the screen's parallel requests created it first.
            await db.rollback()
            shadow = await get_sandbox(db, owner)
            if shadow is None:
                raise
            return shadow
        await db.refresh(shadow)
    return shadow


async def current_user(
    user: User = Depends(real_user), db: AsyncSession = Depends(get_session)
) -> User:
    """Whose data the screens are looking at.

    Every router depends on this and none of them know about the sandbox: the
    substitution happens once, here, so a test dataset is separated by the same
    `user_id` scoping that already separates two people. There is no query in
    the app that could forget to filter it out.
    """
    if not user.sandbox_active:
        return user
    if not get_settings().sandbox_enabled:
        # The gate went away with the toggle still set -- a stale flag must not
        # keep serving test data to someone who can no longer switch it off.
        user.sandbox_active = False
        await db.commit()
        return user
    return await ensure_sandbox(db, user)
