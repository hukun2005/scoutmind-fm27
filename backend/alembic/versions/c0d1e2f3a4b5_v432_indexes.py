"""V4.3.2 Phase 7 performance indexes

Revision ID: c0d1e2f3a4b5
Revises: b9c0d1e2f3a4
Create Date: 2026-11-30

只补最小必要复合索引，均可回滚：

* ``transfer_history (fm_save_id, season, status)``：市场分位与当前赛季统计；
* ``agent_tasks (fm_save_id, status)``：任务列表与活动任务查询。

``player_instances (fm_save_id, club_id)`` 已由 ``b8f3d2a6c1e9`` 创建，本迁移不重复创建。
不删除既有索引，不重建表。
"""

from __future__ import annotations

from alembic import op

revision = "c0d1e2f3a4b5"
down_revision = "b9c0d1e2f3a4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_transfer_save_season_status", "transfer_history", ["fm_save_id", "season", "status"])
    op.create_index("ix_agent_tasks_save_status", "agent_tasks", ["fm_save_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_agent_tasks_save_status", table_name="agent_tasks")
    op.drop_index("ix_transfer_save_season_status", table_name="transfer_history")
