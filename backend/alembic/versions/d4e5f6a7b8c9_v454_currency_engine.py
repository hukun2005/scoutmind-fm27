"""V4.5.4 全球统一货币系统 + 双向学习基础表

Revision ID: d4e5f6a7b8c9
Revises: c8d9e0f1a2b3
Create Date: 2026-12-02

只新增表，不重建/不修改任何既有表，回滚只需 drop 新表：

* ``currency_rate_snapshots``：按日期、来源保存的汇率快照（十进制字符串）；
* ``currency_display_preferences``：用户全局显示币种偏好（不改变原始金额）；
* ``save_currency_profiles``：存档货币识别结果与证据（UNKNOWN 合法）；
* ``currency_conversions``：AI 归一化金额的可追溯记录（原始金额永不丢失）；
* ``club_transfer_relationships``：买方↔卖方俱乐部长期交易关系画像。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d4e5f6a7b8c9"
# PR #57 合并后迁移链变为 c8d9e0f1a2b3 -> d3f1a2b4c5e6 -> 本迁移（单 head）。
down_revision = "d3f1a2b4c5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "currency_rate_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("base_currency", sa.String(length=8), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("rates_json", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.Column("rate_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_manual", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "base_currency", "effective_date", "source", name="uq_currency_rate_base_date_source"
        ),
    )
    op.create_index(
        "ix_currency_rate_base_date", "currency_rate_snapshots", ["base_currency", "effective_date"]
    )

    op.create_table(
        "currency_display_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("display_currency", sa.String(length=8), nullable=False, server_default="EUR"),
        sa.Column("show_original", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("show_rate_source", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("user_id", name="uq_currency_pref_user"),
    )
    op.create_index(
        "ix_currency_display_preferences_user_id",
        "currency_display_preferences",
        ["user_id"],
    )

    op.create_table(
        "save_currency_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("currency", sa.String(length=8)),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="UNKNOWN"),
        sa.Column("confidence", sa.Float()),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="detection"),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("detected_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", name="uq_save_currency_profile_save"),
    )
    op.create_index("ix_save_currency_profiles_fm_save_id", "save_currency_profiles", ["fm_save_id"])

    op.create_table(
        "currency_conversions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("scope_type", sa.String(length=24), nullable=False),
        sa.Column("scope_id", sa.Integer(), nullable=False),
        sa.Column("original_amount", sa.Numeric(24, 4)),
        sa.Column("original_currency", sa.String(length=8)),
        sa.Column("target_currency", sa.String(length=8), nullable=False),
        sa.Column("converted_amount", sa.Numeric(24, 4)),
        sa.Column("rate", sa.Numeric(24, 10)),
        sa.Column("rate_date", sa.Date()),
        sa.Column("rate_source", sa.String(length=64)),
        sa.Column("rate_snapshot_id", sa.Integer(), sa.ForeignKey("currency_rate_snapshots.id")),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="UNKNOWN"),
        sa.Column("trust", sa.String(length=24), nullable=False, server_default="UNVERIFIED"),
        sa.Column("converted_at", sa.DateTime(), nullable=False),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "fm_save_id",
            "scope_type",
            "scope_id",
            "target_currency",
            name="uq_currency_conversion_scope",
        ),
    )
    op.create_index("ix_currency_conversions_fm_save_id", "currency_conversions", ["fm_save_id"])
    op.create_index(
        "ix_currency_conversion_save_scope", "currency_conversions", ["fm_save_id", "scope_type"]
    )

    op.create_table(
        "club_transfer_relationships",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("buyer_club_id", sa.Integer(), sa.ForeignKey("clubs.id"), nullable=False),
        sa.Column("seller_club_id", sa.Integer(), sa.ForeignKey("clubs.id"), nullable=False),
        sa.Column("last_event_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sample_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stats_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("confidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "fm_save_id", "buyer_club_id", "seller_club_id", name="uq_club_relationship_pair"
        ),
    )
    op.create_index("ix_club_transfer_relationships_fm_save_id", "club_transfer_relationships", ["fm_save_id"])
    op.create_index(
        "ix_club_transfer_relationships_buyer_club_id", "club_transfer_relationships", ["buyer_club_id"]
    )
    op.create_index(
        "ix_club_transfer_relationships_seller_club_id", "club_transfer_relationships", ["seller_club_id"]
    )
    op.create_index(
        "ix_club_relationship_save_buyer", "club_transfer_relationships", ["fm_save_id", "buyer_club_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_club_relationship_save_buyer", table_name="club_transfer_relationships")
    op.drop_index("ix_club_transfer_relationships_seller_club_id", table_name="club_transfer_relationships")
    op.drop_index("ix_club_transfer_relationships_buyer_club_id", table_name="club_transfer_relationships")
    op.drop_index("ix_club_transfer_relationships_fm_save_id", table_name="club_transfer_relationships")
    op.drop_table("club_transfer_relationships")

    op.drop_index("ix_currency_conversion_save_scope", table_name="currency_conversions")
    op.drop_index("ix_currency_conversions_fm_save_id", table_name="currency_conversions")
    op.drop_table("currency_conversions")

    op.drop_index("ix_save_currency_profiles_fm_save_id", table_name="save_currency_profiles")
    op.drop_table("save_currency_profiles")

    op.drop_index("ix_currency_display_preferences_user_id", table_name="currency_display_preferences")
    op.drop_table("currency_display_preferences")

    op.drop_index("ix_currency_rate_base_date", table_name="currency_rate_snapshots")
    op.drop_table("currency_rate_snapshots")
