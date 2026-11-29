"""V4.3 Phase 6 decision records

Revision ID: f7a8b9c0d1e2
Revises: e6f7a8b9c0d1
Create Date: 2026-11-29

只新增 AI 建议追踪表，不修改历史 migration：

* ``decision_records``：建议 → 采纳 → 真实结果 的完整链路；
  ``dedupe_key`` 保证同一建议重复记录不会重复计数；
  成交金额未知保持 NULL（绝不补 0），并可选关联既有的 ``transfer_feedback``。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f7a8b9c0d1e2"
down_revision = "e6f7a8b9c0d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "decision_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False, index=True),
        sa.Column("task_id", sa.String(length=36), nullable=True, index=True),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("career_spell_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False, server_default="general"),
        sa.Column("subject_type", sa.String(length=16), nullable=False, server_default="general"),
        sa.Column("subject_id", sa.Integer(), nullable=True),
        sa.Column("subject_name", sa.String(length=128), nullable=True),
        sa.Column("direction", sa.String(length=8), nullable=True),
        sa.Column("action", sa.String(length=32), nullable=True),
        sa.Column("confidence", sa.String(length=16), nullable=True),
        sa.Column("recommendation_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="proposed"),
        sa.Column("outcome", sa.String(length=16), nullable=True),
        sa.Column("outcome_amount", sa.Float(), nullable=True),
        sa.Column("feedback_id", sa.Integer(), sa.ForeignKey("transfer_feedback.id"), nullable=True),
        sa.Column("note", sa.String(length=256), nullable=True),
        sa.Column("adopted_at", sa.DateTime(), nullable=True),
        sa.Column("outcome_at", sa.DateTime(), nullable=True),
        sa.Column("source", sa.String(length=24), nullable=False, server_default="agent"),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("dedupe_key", name="uq_decision_records_dedupe"),
    )
    op.create_index(
        "ix_decision_records_save_created",
        "decision_records",
        ["fm_save_id", "created_at"],
    )
    op.create_index(
        "ix_decision_records_save_status",
        "decision_records",
        ["fm_save_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_decision_records_save_status", table_name="decision_records")
    op.drop_index("ix_decision_records_save_created", table_name="decision_records")
    op.drop_table("decision_records")
