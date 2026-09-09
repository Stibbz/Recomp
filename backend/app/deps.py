from __future__ import annotations

import hashlib

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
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


async def current_user(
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
    """
    settings = get_settings()
    if settings.trust_auth_headers:
        username = request.headers.get(settings.authentik_username_header)
        email = request.headers.get(settings.authentik_email_header)
    else:
        username, email = settings.dev_username, None

    if not username:
        raise HTTPException(status_code=401, detail="unauthenticated")

    user = await db.scalar(select(User).where(User.authentik_username == username))
    if user is None:
        user = User(authentik_username=username, email=email)
        db.add(user)
        await db.flush()
    elif user.email is None and email:
        # Email is informational; the username is the identity key. Only fill it
        # in, never chase changes -- the column is unique and a swap between two
        # accounts would otherwise 500.
        user.email = email
    await db.commit()
    await db.refresh(user)
    return user
