"""downgrade unverified free transfers

Revision ID: a7c3e9f1b2d4
Revises: e5f6a7b8c9d0
Create Date: 2026-12-03 15:30:00.000000

任务书 4.4：仅凭“卖方缺失 + 费用为 0”不能确认自由转会。
账本历史写入的 ``free`` 全部来自该推断，缺少合同到期/解约证据，
因此统一降级为 ``free_unverified``；真正的 ``free`` 需由后续证据回填。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "a7c3e9f1b2d4"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE transfer_history "
            "SET transfer_type = 'free_unverified' "
            "WHERE source = 'fm27_transfer_man' AND transfer_type = 'free'"
        )
    )


def downgrade() -> None:
    # 降级恢复旧口径（卖方缺失 + 费用为 0 视为 free），仅用于回滚兼容。
    op.execute(
        sa.text(
            "UPDATE transfer_history "
            "SET transfer_type = 'free' "
            "WHERE source = 'fm27_transfer_man' AND transfer_type = 'free_unverified'"
        )
    )
