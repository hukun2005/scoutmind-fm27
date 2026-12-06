"""V6.3 permanent raw transfer observation ledger + capture health

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-12-06

Adds:

* ``raw_transfer_observations`` — append-only snapshot of every raw transfer read from
  FM27, captured before the game clears its rolling ``transfer_man`` ledger;
* ``capture_health`` — one row per save with scan timestamps and counters.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "f2a3b4c5d6e7"
down_revision = "e1f2a3b4c5d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "raw_transfer_observations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fm_save_id", sa.Integer(), nullable=False),
        sa.Column("save_scope_key", sa.String(length=64), nullable=True),
        sa.Column("observation_key", sa.String(length=64), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_record_id", sa.String(length=64), nullable=False),
        sa.Column("raw_payload_json", sa.Text(), nullable=False),
        sa.Column("raw_payload_hash", sa.String(length=64), nullable=True),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
        sa.Column("game_date", sa.Date(), nullable=True),
        sa.Column("game_version", sa.String(length=64), nullable=True),
        sa.Column("player_uid", sa.String(length=64), nullable=True),
        sa.Column("buyer_club_uid", sa.String(length=64), nullable=True),
        sa.Column("seller_club_uid", sa.String(length=64), nullable=True),
        sa.Column("transfer_type", sa.String(length=24), nullable=True),
        sa.Column("transfer_status", sa.String(length=24), nullable=False),
        sa.Column("source_confidence", sa.Float(), nullable=True),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="UNVERIFIED"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["fm_save_id"], ["fm_saves.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fm_save_id", "observation_key", name="uq_raw_obs_save_key"),
    )
    op.create_index("ix_raw_obs_save_record", "raw_transfer_observations", ["fm_save_id", "source_record_id"])
    op.create_index("ix_raw_obs_save_status", "raw_transfer_observations", ["fm_save_id", "transfer_status"])
    op.create_index("ix_raw_obs_save_observed", "raw_transfer_observations", ["fm_save_id", "observed_at"])
    op.create_index("ix_raw_transfer_observations_save_scope_key", "raw_transfer_observations", ["save_scope_key"])

    op.create_table(
        "capture_health",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fm_save_id", sa.Integer(), nullable=False),
        sa.Column("save_scope_key", sa.String(length=64), nullable=True),
        sa.Column("current_save_id", sa.String(length=64), nullable=True),
        sa.Column("last_scan_at", sa.DateTime(), nullable=True),
        sa.Column("last_success_at", sa.DateTime(), nullable=True),
        sa.Column("discovered_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("saved_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("parse_failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source_gap_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("scan_health", sa.String(length=16), nullable=False, server_default="UNKNOWN"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["fm_save_id"], ["fm_saves.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fm_save_id", name="uq_capture_health_save"),
    )
    op.create_index("ix_capture_health_fm_save_id", "capture_health", ["fm_save_id"])


def downgrade() -> None:
    op.drop_index("ix_capture_health_fm_save_id", table_name="capture_health")
    op.drop_table("capture_health")

    op.drop_index("ix_raw_transfer_observations_save_scope_key", table_name="raw_transfer_observations")
    op.drop_index("ix_raw_obs_save_observed", table_name="raw_transfer_observations")
    op.drop_index("ix_raw_obs_save_status", table_name="raw_transfer_observations")
    op.drop_index("ix_raw_obs_save_record", table_name="raw_transfer_observations")
    op.drop_table("raw_transfer_observations")
