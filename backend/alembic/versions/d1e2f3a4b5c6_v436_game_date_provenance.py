"""V4.3.6 game date provenance and transfer read status

Revision ID: d1e2f3a4b5c6
Revises: c0d1e2f3a4b5
Create Date: 2026-12-01

只新增可空列与一个带默认值的计数列，不重建表、不改写历史日期：

* ``player_snapshots`` / ``player_availability``：记录游戏日期的来源与验证状态；
  未验证的赛程日期放在 ``game_date_candidate``，绝不写入 ``game_date``。
* ``import_jobs``：记录 Deal Table 的真实读取状态与逐层计数，避免把读取失败当成 0 条。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d1e2f3a4b5c6"
down_revision = "c0d1e2f3a4b5"
branch_labels = None
depends_on = None


def _date_provenance(table: str) -> None:
    op.add_column(table, sa.Column("game_date_status", sa.String(length=32), nullable=True))
    op.add_column(table, sa.Column("game_date_source", sa.String(length=64), nullable=True))
    op.add_column(table, sa.Column("game_date_candidate", sa.Date(), nullable=True))


def upgrade() -> None:
    _date_provenance("player_snapshots")
    _date_provenance("player_availability")
    op.add_column("import_jobs", sa.Column("transfer_read_status", sa.String(length=32), nullable=True))
    op.add_column(
        "import_jobs",
        sa.Column("transfer_counts_json", sa.Text(), nullable=False, server_default="{}"),
    )
    op.create_table(
        "raw_deal_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("import_job_id", sa.Integer(), sa.ForeignKey("import_jobs.id"), nullable=True),
        sa.Column("scan_id", sa.String(length=64), nullable=True),
        sa.Column("record_index", sa.Integer(), nullable=False),
        sa.Column("raw_json", sa.Text(), nullable=False),
        sa.Column("player_uid", sa.String(length=64), nullable=True),
        sa.Column("from_club_uid", sa.String(length=64), nullable=True),
        sa.Column("to_club_uid", sa.String(length=64), nullable=True),
        sa.Column("status_raw", sa.String(length=24), nullable=True),
        sa.Column("read_status", sa.String(length=16), nullable=False, server_default="RAW"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_raw_deal_records_fm_save_id", "raw_deal_records", ["fm_save_id"])
    op.create_index("ix_raw_deal_records_import_job_id", "raw_deal_records", ["import_job_id"])
    op.create_index("ix_raw_deal_save_scan", "raw_deal_records", ["fm_save_id", "scan_id"])
    op.create_index("ix_raw_deal_job", "raw_deal_records", ["import_job_id"])


def downgrade() -> None:
    op.drop_index("ix_raw_deal_job", table_name="raw_deal_records")
    op.drop_index("ix_raw_deal_save_scan", table_name="raw_deal_records")
    op.drop_index("ix_raw_deal_records_import_job_id", table_name="raw_deal_records")
    op.drop_index("ix_raw_deal_records_fm_save_id", table_name="raw_deal_records")
    op.drop_table("raw_deal_records")
    op.drop_column("import_jobs", "transfer_counts_json")
    op.drop_column("import_jobs", "transfer_read_status")
    for table in ("player_availability", "player_snapshots"):
        op.drop_column(table, "game_date_candidate")
        op.drop_column(table, "game_date_source")
        op.drop_column(table, "game_date_status")
