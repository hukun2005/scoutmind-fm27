"""currency display preference mode

Revision ID: a7c9e1f3b5d7
Revises: e9d8c7b6a5f4
Create Date: 2026-12-04 02:00:00.000000

V4.5.7：新增全局货币模式 ``mode``。

* ``follow_fm27``（默认）：跟随 FM27 游戏内货币，检测到变化即覆盖显示币种；
  历史遗留的 ``source='user'`` 不再永久阻止自动同步。
* ``independent``：用户明确选择的独立显示模式，自动同步不得覆盖。

新增列带服务器默认值，已有用户配置不会被改写。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "a7c9e1f3b5d7"
down_revision = "e9d8c7b6a5f4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("currency_display_preferences") as batch:
        batch.add_column(
            sa.Column(
                "mode",
                sa.String(length=24),
                nullable=False,
                server_default="follow_fm27",
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("currency_display_preferences") as batch:
        batch.drop_column("mode")
