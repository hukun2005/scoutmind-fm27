"""V6.6 save switching + club Chinese names

Revision ID: h4d5e6f7a8b9
Revises: g3c4d5e6f7a8
Create Date: 2026-12-08

两项与「本队阵容」和「爆棚中文库」直接相关的结构修复：

* ``clubs.name_zh`` / ``clubs.name_zh_source``：保存补丁或官方数据库提供的中文俱乐部名，
  英文原名 ``clubs.name`` 永远保留；
* 修正历史遗留的「同一用户多条活动存档」：保留最近更新的那条，其余置为非活动。否则读取器
  会把新存档的扫描结果写进旧存档，阵容分析一直显示旧球队。

迁移只做相加和活动标记修正，不改动任何球员、转会或金额数据，可直接回滚列结构。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "h4d5e6f7a8b9"
down_revision = "g3c4d5e6f7a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("clubs", sa.Column("name_zh", sa.String(length=128), nullable=True))
    op.add_column("clubs", sa.Column("name_zh_source", sa.String(length=48), nullable=True))

    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT id, user_id, updated_at FROM fm_saves "
            "WHERE is_active = TRUE ORDER BY user_id, updated_at DESC, id DESC"
        )
    ).fetchall()
    seen: set[int] = set()
    for save_id, user_id, _updated in rows:
        if user_id in seen:
            connection.execute(
                sa.text("UPDATE fm_saves SET is_active = FALSE WHERE id = :save_id"),
                {"save_id": save_id},
            )
        else:
            seen.add(user_id)


def downgrade() -> None:
    op.drop_column("clubs", "name_zh_source")
    op.drop_column("clubs", "name_zh")
