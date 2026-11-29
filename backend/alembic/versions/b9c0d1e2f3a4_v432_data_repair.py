"""V4.3.2 Phase 6 data repair audit

Revision ID: b9c0d1e2f3a4
Revises: a8b9c0d1e2f3
Create Date: 2026-11-30

新增 ``data_repair_records``：记录格式类自动修复的原始值、修复值、规则、来源与回滚状态。
不改动历史 migration；表可空字段保持兼容。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b9c0d1e2f3a4"
down_revision = "a8b9c0d1e2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "data_repair_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("target_table", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("field", sa.String(length=64), nullable=False),
        sa.Column("old_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.Column("rule_code", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=256), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="applied"),
        sa.Column("actor", sa.String(length=64), nullable=True),
        sa.Column("reverted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_data_repair_records_fm_save_id", "data_repair_records", ["fm_save_id"])
    op.create_index("ix_data_repairs_save_created", "data_repair_records", ["fm_save_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_data_repairs_save_created", table_name="data_repair_records")
    op.drop_index("ix_data_repair_records_fm_save_id", table_name="data_repair_records")
    op.drop_table("data_repair_records")
