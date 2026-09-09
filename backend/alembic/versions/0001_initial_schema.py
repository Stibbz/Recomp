"""Initial schema (BUILD_SPEC §2)

Revision ID: 0001
Revises:
Create Date: 2026-09-08
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

from app.models import DEFAULT_PHOTO_ANGLES, IsoDate, IsoDateTime

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("authentik_username", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("display_name", sa.Text(), nullable=True),
        sa.Column(
            "theme_pref", sa.Text(), server_default=sa.text("'system'"), nullable=False
        ),
        sa.Column(
            "show_bodyfat", sa.Boolean(), server_default=sa.text("1"), nullable=False
        ),
        sa.Column("created_at", IsoDateTime(), nullable=False),
        sa.Column("updated_at", IsoDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("authentik_username", name="uq_users_authentik_username"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )

    op.create_table(
        "ingest_tokens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column("created_at", IsoDateTime(), nullable=False),
        sa.Column("last_used_at", IsoDateTime(), nullable=True),
        sa.Column("revoked_at", IsoDateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_ingest_tokens_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ingest_tokens"),
        sa.UniqueConstraint("token_hash", name="uq_ingest_tokens_token_hash"),
    )
    op.create_index("ix_tokens_hash", "ingest_tokens", ["token_hash"])

    op.create_table(
        "goals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("start_date", IsoDate(), nullable=False),
        sa.Column("start_weight_kg", sa.Float(), nullable=False),
        sa.Column("target_weight_kg", sa.Float(), nullable=False),
        sa.Column("target_date", IsoDate(), nullable=False),
        sa.Column("start_bodyfat_pct", sa.Float(), nullable=True),
        sa.Column("target_bodyfat_pct", sa.Float(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "kcal_per_kg", sa.Float(), server_default=sa.text("7700"), nullable=False
        ),
        sa.Column(
            "tdee_rolling_weeks",
            sa.Integer(),
            server_default=sa.text("6"),
            nullable=False,
        ),
        sa.Column(
            "photo_interval_weeks",
            sa.Integer(),
            server_default=sa.text("4"),
            nullable=False,
        ),
        sa.Column(
            "major_checkpoint_interval_weeks",
            sa.Integer(),
            server_default=sa.text("14"),
            nullable=False,
        ),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False
        ),
        sa.Column("ended_at", IsoDateTime(), nullable=True),
        sa.Column("created_at", IsoDateTime(), nullable=False),
        sa.Column("updated_at", IsoDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_goals_user_id_users", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_goals"),
    )
    # Partial unique index: enforces "one active goal per user" in the database.
    op.create_index(
        "ux_goals_one_active",
        "goals",
        ["user_id"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
    )

    op.create_table(
        "checkpoints",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("week_number", sa.Integer(), nullable=False),
        sa.Column(
            "is_major", sa.Boolean(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("target_weight_kg", sa.Float(), nullable=True),
        sa.Column("target_bodyfat_pct", sa.Float(), nullable=True),
        sa.Column("visual_goal_text", sa.Text(), nullable=True),
        sa.Column(
            "photo_angles_required",
            sa.Text(),
            server_default=sa.text(f"'{DEFAULT_PHOTO_ANGLES}'"),
            nullable=False,
        ),
        sa.Column("created_at", IsoDateTime(), nullable=False),
        sa.Column("updated_at", IsoDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["goal_id"],
            ["goals.id"],
            name="fk_checkpoints_goal_id_goals",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_checkpoints_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_checkpoints"),
        sa.UniqueConstraint("goal_id", "week_number", name="uq_checkpoints_goal_id"),
    )

    op.create_table(
        "progress_entries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("goal_id", sa.Integer(), nullable=True),
        sa.Column("date", IsoDate(), nullable=False),
        sa.Column("weight_kg", sa.Float(), nullable=True),
        sa.Column("bodyfat_pct", sa.Float(), nullable=True),
        sa.Column("waist_cm", sa.Float(), nullable=True),
        sa.Column("chest_cm", sa.Float(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", IsoDateTime(), nullable=False),
        sa.Column("updated_at", IsoDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["goal_id"], ["goals.id"], name="fk_progress_entries_goal_id_goals"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_progress_entries_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_progress_entries"),
        sa.UniqueConstraint("user_id", "date", name="uq_progress_entries_user_id"),
    )

    op.create_table(
        "photos",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("progress_entry_id", sa.Integer(), nullable=False),
        sa.Column("angle", sa.Text(), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("bytes", sa.Integer(), nullable=True),
        sa.Column("created_at", IsoDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["progress_entry_id"],
            ["progress_entries.id"],
            name="fk_photos_progress_entry_id_progress_entries",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_photos"),
        sa.UniqueConstraint(
            "progress_entry_id", "angle", name="uq_photos_progress_entry_id"
        ),
    )

    op.create_table(
        "daily_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("date", IsoDate(), nullable=False),
        sa.Column("weight_kg", sa.Float(), nullable=True),
        sa.Column("calories", sa.Float(), nullable=True),
        sa.Column("weight_source", sa.Text(), nullable=True),
        sa.Column("calories_source", sa.Text(), nullable=True),
        sa.Column("created_at", IsoDateTime(), nullable=False),
        sa.Column("updated_at", IsoDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_daily_logs_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_daily_logs"),
        sa.UniqueConstraint("user_id", "date", name="uq_daily_logs_user_id"),
    )
    op.create_index("ix_daily_user_date", "daily_logs", ["user_id", "date"])

    op.create_table(
        "ingest_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("received_at", IsoDateTime(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=False),
        sa.Column("payload_bytes", sa.Integer(), nullable=True),
        sa.Column("raw_payload", sa.Text(), nullable=True),
        sa.Column("parse_error", sa.Text(), nullable=True),
        sa.Column("dates_written", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_ingest_events_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ingest_events"),
    )
    op.create_index(
        "ix_ingest_user_time",
        "ingest_events",
        ["user_id", sa.text("received_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_ingest_user_time", table_name="ingest_events")
    op.drop_table("ingest_events")
    op.drop_index("ix_daily_user_date", table_name="daily_logs")
    op.drop_table("daily_logs")
    op.drop_table("photos")
    op.drop_table("progress_entries")
    op.drop_table("checkpoints")
    op.drop_index("ux_goals_one_active", table_name="goals")
    op.drop_table("goals")
    op.drop_index("ix_tokens_hash", table_name="ingest_tokens")
    op.drop_table("ingest_tokens")
    op.drop_table("users")
