"""V4.5.3 被动式后台实时数据同步 + 全球交易事件

Revision ID: c8d9e0f1a2b3
Revises: b7c8d9e0f1a2
Create Date: 2026-12-02

新增五张表，不重建任何既有表：

* ``passive_sync_states``：每个存档作用域的后台同步状态与断点；
* ``data_source_health``：每个存档 + 数据源的健康度与能力分级；
* ``global_transfer_events``：全球交易事件聚合视图（未知字段保持 NULL）；
* ``global_transfer_event_transitions``：状态变化（只追加）；
* ``global_transfer_evidence``：独立证据（只追加）。

真实成交仍写入既有 ``transfer_learning_events`` / ``transfer_history``；
本版本不修改这些表的结构。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c8d9e0f1a2b3"
down_revision = "b7c8d9e0f1a2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "passive_sync_states",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer()),
        sa.Column("save_scope_key", sa.String(length=64), nullable=False),
        sa.Column("file_key", sa.String(length=64)),
        sa.Column("game_build", sa.String(length=64)),
        sa.Column("game_date", sa.Date()),
        sa.Column("identity_status", sa.String(length=24), nullable=False, server_default="UNKNOWN"),
        sa.Column("phase", sa.String(length=24), nullable=False, server_default="IDLE"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_tick_at", sa.DateTime()),
        sa.Column("last_success_at", sa.DateTime()),
        sa.Column("last_error", sa.String(length=512)),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("checkpoint_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("metrics_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("notes_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("save_scope_key", name="uq_passive_sync_scope"),
    )
    op.create_index("ix_passive_sync_states_fm_save_id", "passive_sync_states", ["fm_save_id"])
    op.create_index(
        "ix_passive_sync_save_updated", "passive_sync_states", ["fm_save_id", "updated_at"]
    )

    op.create_table(
        "data_source_health",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="UNKNOWN"),
        sa.Column("capability_status", sa.String(length=24), nullable=False, server_default="UNVERIFIED"),
        sa.Column("last_ok_at", sa.DateTime()),
        sa.Column("last_error_at", sa.DateTime()),
        sa.Column("last_error", sa.String(length=512)),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "source_type", name="uq_data_source_health_save_source"),
    )
    op.create_index("ix_data_source_health_fm_save_id", "data_source_health", ["fm_save_id"])

    op.create_table(
        "global_transfer_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("transfer_event_id", sa.String(length=64), nullable=False),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("save_scope_key", sa.String(length=64), nullable=False),
        sa.Column("player_uid", sa.String(length=64)),
        sa.Column("player_name_original", sa.String(length=128)),
        sa.Column("player_name_chinese", sa.String(length=128)),
        sa.Column("source_club_uid", sa.String(length=64)),
        sa.Column("source_club_name", sa.String(length=128)),
        sa.Column("destination_club_uid", sa.String(length=64)),
        sa.Column("destination_club_name", sa.String(length=128)),
        sa.Column("transfer_type", sa.String(length=24)),
        sa.Column("transaction_status", sa.String(length=24), nullable=False, server_default="UNKNOWN"),
        sa.Column("transfer_date", sa.Date()),
        sa.Column("announcement_date", sa.Date()),
        sa.Column("effective_date", sa.Date()),
        sa.Column("transfer_fee_original", sa.Float()),
        sa.Column("currency", sa.String(length=8)),
        sa.Column("normalized_fee", sa.Float()),
        sa.Column("loan_fee", sa.Float()),
        sa.Column("wage_contribution", sa.Float()),
        sa.Column("add_ons", sa.Float()),
        sa.Column("sell_on_clause", sa.Float()),
        sa.Column("contract_length", sa.Integer()),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="low"),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="UNVERIFIED"),
        sa.Column("evidence_class", sa.String(length=24), nullable=False, server_default="OBSERVED_FACT"),
        sa.Column("evidence_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_bilateral", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("conflict_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "dedupe_key", name="uq_global_transfer_save_dedupe"),
    )
    op.create_index("ix_global_transfer_events_fm_save_id", "global_transfer_events", ["fm_save_id"])
    op.create_index(
        "ix_global_transfer_events_transfer_event_id", "global_transfer_events", ["transfer_event_id"]
    )
    op.create_index(
        "ix_global_transfer_save_status", "global_transfer_events", ["fm_save_id", "transaction_status"]
    )
    op.create_index(
        "ix_global_transfer_save_date", "global_transfer_events", ["fm_save_id", "transfer_date"]
    )
    op.create_index(
        "ix_global_transfer_save_player", "global_transfer_events", ["fm_save_id", "player_uid"]
    )
    op.create_index("ix_global_transfer_save_scope", "global_transfer_events", ["save_scope_key"])

    op.create_table(
        "global_transfer_event_transitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "event_id",
            sa.Integer(),
            sa.ForeignKey("global_transfer_events.id"),
            nullable=False,
        ),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("from_status", sa.String(length=24)),
        sa.Column("to_status", sa.String(length=24), nullable=False),
        sa.Column("evidence_key", sa.String(length=64), nullable=False),
        sa.Column("evidence_class", sa.String(length=24), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=256)),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "event_id", "to_status", "evidence_key", name="uq_global_transition_event_status_evidence"
        ),
    )
    op.create_index(
        "ix_global_transfer_event_transitions_event_id",
        "global_transfer_event_transitions",
        ["event_id"],
    )
    op.create_index(
        "ix_global_transfer_event_transitions_fm_save_id",
        "global_transfer_event_transitions",
        ["fm_save_id"],
    )
    op.create_index(
        "ix_global_transition_event_time",
        "global_transfer_event_transitions",
        ["event_id", "observed_at"],
    )

    op.create_table(
        "global_transfer_evidence",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("global_transfer_events.id")),
        sa.Column("evidence_key", sa.String(length=64), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("evidence_class", sa.String(length=24), nullable=False),
        sa.Column("source_ref", sa.String(length=256)),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "event_id", "evidence_key", name="uq_global_evidence_event_key"),
    )
    op.create_index("ix_global_transfer_evidence_fm_save_id", "global_transfer_evidence", ["fm_save_id"])
    op.create_index("ix_global_transfer_evidence_event_id", "global_transfer_evidence", ["event_id"])
    op.create_index(
        "ix_global_evidence_save_source", "global_transfer_evidence", ["fm_save_id", "source_type"]
    )


def downgrade() -> None:
    op.drop_index("ix_global_evidence_save_source", table_name="global_transfer_evidence")
    op.drop_index("ix_global_transfer_evidence_event_id", table_name="global_transfer_evidence")
    op.drop_index("ix_global_transfer_evidence_fm_save_id", table_name="global_transfer_evidence")
    op.drop_table("global_transfer_evidence")

    op.drop_index("ix_global_transition_event_time", table_name="global_transfer_event_transitions")
    op.drop_index(
        "ix_global_transfer_event_transitions_fm_save_id",
        table_name="global_transfer_event_transitions",
    )
    op.drop_index(
        "ix_global_transfer_event_transitions_event_id",
        table_name="global_transfer_event_transitions",
    )
    op.drop_table("global_transfer_event_transitions")

    op.drop_index("ix_global_transfer_save_scope", table_name="global_transfer_events")
    op.drop_index("ix_global_transfer_save_player", table_name="global_transfer_events")
    op.drop_index("ix_global_transfer_save_date", table_name="global_transfer_events")
    op.drop_index("ix_global_transfer_save_status", table_name="global_transfer_events")
    op.drop_index(
        "ix_global_transfer_events_transfer_event_id", table_name="global_transfer_events"
    )
    op.drop_index("ix_global_transfer_events_fm_save_id", table_name="global_transfer_events")
    op.drop_table("global_transfer_events")

    op.drop_index("ix_data_source_health_fm_save_id", table_name="data_source_health")
    op.drop_table("data_source_health")

    op.drop_index("ix_passive_sync_save_updated", table_name="passive_sync_states")
    op.drop_index("ix_passive_sync_states_fm_save_id", table_name="passive_sync_states")
    op.drop_table("passive_sync_states")
