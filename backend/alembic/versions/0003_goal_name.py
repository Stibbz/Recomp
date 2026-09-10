"""A name on a goal

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-10

Nullable on purpose. Every existing goal predates the field, and a plan is no
less usable for being called nothing -- the screens describe it by its dates
when there is no name.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("goals", sa.Column("name", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("goals", "name")
