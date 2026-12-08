"""V6.6.11：为存档增加起始边界字段。

Revision ID: i5e6f7a8b9c0
Revises: h4d5e6f7a8b9
Create Date: 2026-12-08
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "i5e6f7a8b9c0"
down_revision = "h4d5e6f7a8b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("fm_saves") as batch:
        batch.add_column(sa.Column("start_game_date", sa.Date(), nullable=True))
        batch.add_column(sa.Column("start_season", sa.String(length=16), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("fm_saves") as batch:
        batch.drop_column("start_season")
        batch.drop_column("start_game_date")
