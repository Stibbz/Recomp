"""Per-value exclusion flags, and an 8-week TDEE window

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-09

The flags are user state. Ingest writes values and sources only, so a re-push of
a date whose food log was switched off must never switch it back on.

The window default moves 6 -> 8: it is now a span length rather than a count of
qualifying weeks, and 8 sits near the minimum of noise-plus-lag. Rows still
carrying the old default are moved with it; anything deliberately set to another
value is left alone.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

OLD_DEFAULT_WEEKS = 6
NEW_DEFAULT_WEEKS = 8


def upgrade() -> None:
    op.add_column(
        "daily_logs",
        sa.Column(
            "weight_excluded", sa.Boolean(), server_default=sa.text("0"), nullable=False
        ),
    )
    op.add_column(
        "daily_logs",
        sa.Column(
            "calories_excluded",
            sa.Boolean(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )

    with op.batch_alter_table("goals") as batch:
        batch.alter_column(
            "tdee_rolling_weeks",
            existing_type=sa.Integer(),
            existing_nullable=False,
            server_default=sa.text(str(NEW_DEFAULT_WEEKS)),
        )

    op.execute(
        sa.text(
            "UPDATE goals SET tdee_rolling_weeks = :new "
            "WHERE tdee_rolling_weeks = :old"
        ).bindparams(new=NEW_DEFAULT_WEEKS, old=OLD_DEFAULT_WEEKS)
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE goals SET tdee_rolling_weeks = :old "
            "WHERE tdee_rolling_weeks = :new"
        ).bindparams(new=NEW_DEFAULT_WEEKS, old=OLD_DEFAULT_WEEKS)
    )
    with op.batch_alter_table("goals") as batch:
        batch.alter_column(
            "tdee_rolling_weeks",
            existing_type=sa.Integer(),
            existing_nullable=False,
            server_default=sa.text(str(OLD_DEFAULT_WEEKS)),
        )
    op.drop_column("daily_logs", "calories_excluded")
    op.drop_column("daily_logs", "weight_excluded")
