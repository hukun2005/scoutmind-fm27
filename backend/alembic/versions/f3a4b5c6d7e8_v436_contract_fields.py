"""V4.3.6 per-field contract capability

Revision ID: f3a4b5c6d7e8
Revises: e2f3a4b5c6d7
Create Date: 2026-12-01

只给 ``player_snapshots`` 增加一个可空 JSON 文本列，不重建表、不改写既有合同字段：

* ``contract_fields_json``：读取器按字段输出的合同能力（value/status/source/reason）。
  NULL 表示来源没有提供分字段合同数据，不能推断合同不存在。

``wage`` 与 ``contract_end`` 仍保留为扁平列，供既有查询与筛选使用。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f3a4b5c6d7e8"
down_revision = "e2f3a4b5c6d7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("player_snapshots", sa.Column("contract_fields_json", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("player_snapshots", "contract_fields_json")
