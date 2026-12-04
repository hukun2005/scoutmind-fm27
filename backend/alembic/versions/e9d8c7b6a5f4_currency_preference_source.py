"""currency display preference source

Revision ID: e9d8c7b6a5f4
Revises: b8d4f0a2c3e5
Create Date: 2026-12-03 23:40:00.000000

V4.5.7：记录全局显示币种的来源。

* ``default``：系统默认（EUR）；
* ``user``：用户显式选择，自动同步不得覆盖；
* ``save_detection``：由 FM27 游戏内货币识别自动同步。

新增列带服务器默认值，已有用户配置不会被改写。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "e9d8c7b6a5f4"
down_revision = "b8d4f0a2c3e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("currency_display_preferences") as batch:
        batch.add_column(
            sa.Column(
                "source",
                sa.String(length=24),
                nullable=False,
                server_default="default",
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("currency_display_preferences") as batch:
        batch.drop_column("source")
