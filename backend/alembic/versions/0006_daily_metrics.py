"""A narrow table for metrics with no column of their own

Revision ID: 0006
Revises: 0005
Create Date: 2026-09-11

The phones now post a metric-named payload, so one Shortcut serves every Health
quantity and adding another costs nothing on the phone. Macros and steps land
here: collected now so the history exists by the time anything reads them,
without a column and a migration per metric.

Weight and dietary energy stay on `daily_logs` -- the TDEE maths, the exclusion
flags and the metrics endpoints are all built on those two columns.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "daily_metrics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Text(), nullable=False),
        sa.Column("metric", sa.Text(), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("unit", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_daily_metrics_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_daily_metrics"),
        sa.UniqueConstraint(
            "user_id", "date", "metric", name="uq_daily_metrics_user_id"
        ),
    )
    op.create_index(
        "ix_daily_metrics_user_metric_date",
        "daily_metrics",
        ["user_id", "metric", "date"],
    )


def downgrade() -> None:
    op.drop_index("ix_daily_metrics_user_metric_date", table_name="daily_metrics")
    op.drop_table("daily_metrics")
