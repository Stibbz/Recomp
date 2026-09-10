"""A shadow user holding a test dataset

Revision ID: 0005
Revises: 0004
Create Date: 2026-09-10

Isolation by user_id rather than by a flag on the rows. Every table is already
scoped that way, so a second user row separates a test dataset from real data
without a filter in a single query -- and `UniqueConstraint(user_id, date)`
keeps a test day and a real day on the same date from colliding, which a row
flag could not.

`sandbox_active` lives on the real row and is read by `deps.current_user`;
`sandbox_of_user_id` marks the shadow and points back at its owner. Deleting the
shadow row cascades the dataset away.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(
            sa.Column(
                "sandbox_active",
                sa.Boolean(),
                server_default=sa.text("0"),
                nullable=False,
            )
        )
        batch.add_column(sa.Column("sandbox_of_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_users_sandbox_of_user_id_users",
            "users",
            ["sandbox_of_user_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("fk_users_sandbox_of_user_id_users", type_="foreignkey")
        batch.drop_column("sandbox_of_user_id")
        batch.drop_column("sandbox_active")
