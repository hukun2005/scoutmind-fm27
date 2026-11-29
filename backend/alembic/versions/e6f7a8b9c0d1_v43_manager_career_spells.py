"""V4.3 Phase 5 manager career spells

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
Create Date: 2026-11-29

只新增经理任期区间表，不修改历史 migration：

* ``manager_career_spells``：每次「执教俱乐部变化」关闭旧区间并开启新区间；
  A→B→A 产生三段，历史区间保留原始俱乐部与经理标识，不被覆盖。
* ``manager_name`` 可空：Reader 未提供经理身份时保持 NULL + ``manager_status='unknown'``，
  依赖经理的归因结论标记 BLOCKED，绝不推断姓名。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e6f7a8b9c0d1"
down_revision = "d5e6f7a8b9c0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "manager_career_spells",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False, index=True),
        sa.Column("club_id", sa.Integer(), nullable=True),
        sa.Column("club_uid", sa.String(length=64), nullable=True),
        sa.Column("club_name", sa.String(length=128), nullable=True),
        sa.Column("manager_name", sa.String(length=128), nullable=True),
        sa.Column("manager_status", sa.String(length=16), nullable=False, server_default="unknown"),
        sa.Column("season", sa.String(length=16), nullable=True),
        sa.Column("start_game_date", sa.Date(), nullable=True),
        sa.Column("end_game_date", sa.Date(), nullable=True),
        sa.Column("start_observed_at", sa.DateTime(), nullable=False),
        sa.Column("end_observed_at", sa.DateTime(), nullable=True),
        sa.Column("source", sa.String(length=24), nullable=False, server_default="import"),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="none"),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_manager_spells_save_time",
        "manager_career_spells",
        ["fm_save_id", "start_observed_at"],
    )
    op.create_index(
        "ix_manager_spells_save_current",
        "manager_career_spells",
        ["fm_save_id", "is_current"],
    )


def downgrade() -> None:
    op.drop_index("ix_manager_spells_save_current", table_name="manager_career_spells")
    op.drop_index("ix_manager_spells_save_time", table_name="manager_career_spells")
    op.drop_table("manager_career_spells")
