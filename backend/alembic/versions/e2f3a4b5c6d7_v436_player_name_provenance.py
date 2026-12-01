"""V4.3.6 player name provenance

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-12-01

只给 ``players`` 增加三个可空列，不重建表、不改写任何既有姓名：

* ``name_zh``：游戏自身数据提供的官方中文名；没有可靠中文名时为 NULL。
* ``name_source``：中文名或原名的来源（渲染缓存 / 官方词表 / 游戏内存）。
* ``name_status``：当前展示名的验证状态（见协议 ``PLAYER_NAME_STATUSES``）。

姓名是可变展示属性，身份仍由 ``player_instances.save_local_uid`` 决定。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e2f3a4b5c6d7"
down_revision = "d1e2f3a4b5c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("players", sa.Column("name_zh", sa.String(length=128), nullable=True))
    op.add_column("players", sa.Column("name_source", sa.String(length=64), nullable=True))
    op.add_column("players", sa.Column("name_status", sa.String(length=32), nullable=True))


def downgrade() -> None:
    op.drop_column("players", "name_status")
    op.drop_column("players", "name_source")
    op.drop_column("players", "name_zh")
