"""currency index calibrations

Revision ID: b8d4f0a2c3e5
Revises: a7c3e9f1b2d4
Create Date: 2026-12-03 19:20:00.000000

V4.5.6：登记 FM27 偏好文件“货币索引 → ISO 4217”的真实校准记录。
只允许 VERIFIED_MAPPING + 构建匹配的条目自动应用；历史数据不做任何改写。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "b8d4f0a2c3e5"
down_revision = "a7c3e9f1b2d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "currency_index_calibrations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("game_build", sa.String(length=64), nullable=True),
        sa.Column("currency_index", sa.Integer(), nullable=False),
        sa.Column("iso_code", sa.String(length=8), nullable=False),
        sa.Column("label", sa.String(length=64), nullable=True),
        sa.Column("symbol", sa.String(length=16), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("method", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "verification",
            sa.String(length=24),
            nullable=False,
            server_default="UNVERIFIED_MAPPING",
        ),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "game_build", "currency_index", name="uq_currency_calibration_build_index"
        ),
    )
    op.create_index(
        "ix_currency_index_calibrations_game_build",
        "currency_index_calibrations",
        ["game_build"],
    )
    op.create_index(
        "ix_currency_index_calibrations_currency_index",
        "currency_index_calibrations",
        ["currency_index"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_currency_index_calibrations_currency_index",
        table_name="currency_index_calibrations",
    )
    op.drop_index(
        "ix_currency_index_calibrations_game_build",
        table_name="currency_index_calibrations",
    )
    op.drop_table("currency_index_calibrations")
