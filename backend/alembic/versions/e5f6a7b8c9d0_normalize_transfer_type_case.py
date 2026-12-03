"""normalize transfer_type to lowercase

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-03 10:00:00.000000

V4.5.5 账本曾把 ``transfer_type`` 写成大写（FREE/LOAN/PERMANENT），
而既有导入器、价格统计口径（NON_STAT_TYPES）与前端枚举都是小写。
本迁移把历史行统一为小写，避免自由转会/租借被当成正式转会计入价格统计。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE transfer_history "
            "SET transfer_type = lower(transfer_type) "
            "WHERE transfer_type IS NOT NULL AND transfer_type <> lower(transfer_type)"
        )
    )


def downgrade() -> None:
    # 无法可靠还原哪些值原本是大写（可能本来就来自小写导入器），因此不回写。
    pass
