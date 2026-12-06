"""V6.2 historical transfer sources (club monthly net transfers + player season club)

Revision ID: e1f2a3b4c5d6
Revises: a7c9e1f3b5d7
Create Date: 2026-12-06

Adds two save-scoped history tables fed by the fmsave readers that were previously
unused by the pipeline:

* ``club_transfer_amount_months`` — club monthly net transfer flow (aggregate, not per-transfer);
* ``player_season_club_history`` — player's club per season (no per-transfer date/seller/fee).
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "e1f2a3b4c5d6"
down_revision = "a7c9e1f3b5d7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "club_transfer_amount_months",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fm_save_id", sa.Integer(), nullable=False),
        sa.Column("club_id", sa.Integer(), nullable=True),
        sa.Column("club_uid", sa.String(length=64), nullable=True),
        sa.Column("club_name", sa.String(length=128), nullable=True),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("net_transfers", sa.BigInteger(), nullable=True),
        sa.Column("balance", sa.BigInteger(), nullable=True),
        sa.Column("income_excluding_transfers", sa.BigInteger(), nullable=True),
        sa.Column("expenditure_excluding_transfers", sa.BigInteger(), nullable=True),
        sa.Column("total_income", sa.BigInteger(), nullable=True),
        sa.Column("total_expenditure", sa.BigInteger(), nullable=True),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("granularity", sa.String(length=16), nullable=False, server_default="AGGREGATE"),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_record_id", sa.String(length=64), nullable=False),
        sa.Column("raw_payload_hash", sa.String(length=64), nullable=True),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="UNVERIFIED"),
        sa.Column("game_date", sa.Date(), nullable=True),
        sa.Column("raw_payload_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["fm_save_id"], ["fm_saves.id"]),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fm_save_id", "source_record_id", name="uq_club_finance_save_record"),
    )
    op.create_index("ix_club_finance_save_month", "club_transfer_amount_months", ["fm_save_id", "month"])
    op.create_index("ix_club_finance_save_record_id", "club_transfer_amount_months", ["source_record_id"])
    op.create_index("ix_club_transfer_amount_months_club_id", "club_transfer_amount_months", ["club_id"])
    op.create_index("ix_club_transfer_amount_months_club_uid", "club_transfer_amount_months", ["club_uid"])

    op.create_table(
        "player_season_club_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fm_save_id", sa.Integer(), nullable=False),
        sa.Column("player_uid", sa.String(length=64), nullable=True),
        sa.Column("player_name", sa.String(length=128), nullable=True),
        sa.Column("club_id", sa.Integer(), nullable=True),
        sa.Column("club_uid", sa.String(length=64), nullable=True),
        sa.Column("club_name", sa.String(length=128), nullable=True),
        sa.Column("season_year", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_record_id", sa.String(length=64), nullable=False),
        sa.Column("raw_payload_hash", sa.String(length=64), nullable=True),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="UNVERIFIED"),
        sa.Column("game_date", sa.Date(), nullable=True),
        sa.Column("raw_payload_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["fm_save_id"], ["fm_saves.id"]),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fm_save_id", "source_record_id", name="uq_player_season_save_record"),
    )
    op.create_index("ix_player_season_save_season", "player_season_club_history", ["fm_save_id", "season_year"])
    op.create_index("ix_player_season_club_history_player_uid", "player_season_club_history", ["player_uid"])
    op.create_index("ix_player_season_club_history_club_id", "player_season_club_history", ["club_id"])


def downgrade() -> None:
    op.drop_index("ix_player_season_club_history_club_id", table_name="player_season_club_history")
    op.drop_index("ix_player_season_club_history_player_uid", table_name="player_season_club_history")
    op.drop_index("ix_player_season_save_season", table_name="player_season_club_history")
    op.drop_table("player_season_club_history")

    op.drop_index("ix_club_transfer_amount_months_club_uid", table_name="club_transfer_amount_months")
    op.drop_index("ix_club_transfer_amount_months_club_id", table_name="club_transfer_amount_months")
    op.drop_index("ix_club_finance_save_record_id", table_name="club_transfer_amount_months")
    op.drop_index("ix_club_finance_save_month", table_name="club_transfer_amount_months")
    op.drop_table("club_transfer_amount_months")
