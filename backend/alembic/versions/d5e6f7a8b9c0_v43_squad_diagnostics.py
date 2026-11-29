"""V4.3 Phase 4 squad diagnostics snapshots

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
Create Date: 2026-11-29

只新增数组诊断快照表，不修改历史 migration：

* ``squad_diagnostics``：每次输入变化写一条完整诊断 + 与上一份的差异；
  输入指纹相同的重复触发不会新增行（由服务层保证）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d5e6f7a8b9c0"
down_revision = "c4d5e6f7a8b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "squad_diagnostics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False, index=True),
        sa.Column("trigger", sa.String(length=32), nullable=False),
        sa.Column("season", sa.String(length=16), nullable=True),
        sa.Column("game_date", sa.Date(), nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False, index=True),
        sa.Column("confidence", sa.String(length=16), nullable=False),
        sa.Column("algorithm_version", sa.String(length=32), nullable=False),
        sa.Column("inputs_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("changes_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_squad_diagnostics_save_time", "squad_diagnostics", ["fm_save_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_squad_diagnostics_save_time", table_name="squad_diagnostics")
    op.drop_table("squad_diagnostics")
