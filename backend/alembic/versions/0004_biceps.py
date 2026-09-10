"""A biceps measurement on a progress entry

Revision ID: 0004
Revises: 0003
Create Date: 2026-09-10

Nullable like every other measurement on the entry: a check-in with only a
photo is still a check-in, and nothing in the app requires a tape at all.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("progress_entries", sa.Column("biceps_cm", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("progress_entries", "biceps_cm")
