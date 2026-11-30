"""V4.3.2 Phase 1.3 agent task context fencing

Revision ID: a8b9c0d1e2f3
Revises: f7a8b9c0d1e2
Create Date: 2026-11-30

为 ``agent_tasks`` 增加俱乐部上下文绑定字段，并新增 ``(fm_save_id, context_version)`` 索引：

* ``club_id`` / ``career_spell_id``：任务创建时执教的俱乐部与任期；
* ``context_version``：身份类上下文摘要，切换俱乐部/任期后旧任务据此判定 stale；
* ``data_version``：阵容/财务/战术数据摘要，用于追溯任务基于哪一版数据；
* ``manager_identity_status``：创建时的经理身份状态，便于排查归因。

不修改历史 migration；列可空，兼容既有任务行（旧任务没有版本信息时不做 stale 判定）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a8b9c0d1e2f3"
down_revision = "f7a8b9c0d1e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("agent_tasks") as batch:
        batch.add_column(sa.Column("club_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("career_spell_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("context_version", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("data_version", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("manager_identity_status", sa.String(length=32), nullable=True))
        batch.create_index("ix_agent_tasks_context", ["fm_save_id", "context_version"])


def downgrade() -> None:
    with op.batch_alter_table("agent_tasks") as batch:
        batch.drop_index("ix_agent_tasks_context")
        batch.drop_column("manager_identity_status")
        batch.drop_column("data_version")
        batch.drop_column("context_version")
        batch.drop_column("career_spell_id")
        batch.drop_column("club_id")
