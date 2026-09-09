"""Temporary admin CLI so the ingest endpoint is testable before the UI exists.

BUILD_SPEC §11 Phase 3. Retire this in Phase 7, once the settings page issues
tokens (§7 `POST /api/me/tokens`).

    docker compose exec health python -m app.cli issue-token stibbz --label "iPhone"
    docker compose exec health python -m app.cli list-tokens stibbz
    docker compose exec health python -m app.cli revoke-token 3
"""

from __future__ import annotations

import argparse
import asyncio
import secrets

from sqlalchemy import select

from .db import SessionLocal
from .deps import hash_token
from .models import IngestToken, User, utcnow


async def _get_or_create_user(session, username: str) -> User:
    user = await session.scalar(
        select(User).where(User.authentik_username == username)
    )
    if user is None:
        user = User(authentik_username=username)
        session.add(user)
        await session.flush()
        print(f"created user {username!r} (id={user.id})")
    return user


async def issue_token(username: str, label: str | None) -> None:
    raw = secrets.token_urlsafe(32)
    async with SessionLocal() as session:
        user = await _get_or_create_user(session, username)
        session.add(
            IngestToken(user_id=user.id, token_hash=hash_token(raw), label=label)
        )
        await session.commit()

    print(f"\ningest token for {username}:\n\n    {raw}\n")
    print("This is the only time it is shown. Store it in Health Auto Export as")
    print("an Authorization header:\n")
    print(f"    Authorization: Bearer {raw}\n")


async def list_tokens(username: str) -> None:
    async with SessionLocal() as session:
        user = await session.scalar(
            select(User).where(User.authentik_username == username)
        )
        if user is None:
            print(f"no such user: {username}")
            return
        rows = await session.scalars(
            select(IngestToken).where(IngestToken.user_id == user.id)
        )
        for row in rows:
            state = "revoked" if row.revoked_at else "active"
            last = row.last_used_at.isoformat() if row.last_used_at else "never used"
            print(f"{row.id:>4}  {state:<8}  {last:<32}  {row.label or ''}")


async def revoke_token(token_id: int) -> None:
    async with SessionLocal() as session:
        row = await session.get(IngestToken, token_id)
        if row is None:
            print(f"no such token: {token_id}")
            return
        row.revoked_at = utcnow()
        await session.commit()
        print(f"revoked token {token_id}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    issue = sub.add_parser("issue-token", help="create a token, printed once")
    issue.add_argument("username", help="Authentik username")
    issue.add_argument("--label", default=None, help='e.g. "Ruben\'s iPhone"')

    listing = sub.add_parser("list-tokens")
    listing.add_argument("username")

    revoke = sub.add_parser("revoke-token")
    revoke.add_argument("token_id", type=int)

    args = parser.parse_args()
    if args.command == "issue-token":
        asyncio.run(issue_token(args.username, args.label))
    elif args.command == "list-tokens":
        asyncio.run(list_tokens(args.username))
    elif args.command == "revoke-token":
        asyncio.run(revoke_token(args.token_id))


if __name__ == "__main__":
    main()
