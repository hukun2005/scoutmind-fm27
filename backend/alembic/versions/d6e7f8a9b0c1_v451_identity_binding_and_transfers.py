"""V4.5.1 save identity bindings and reconstructed transfers

Revision ID: d6e7f8a9b0c1
Revises: c5d6e7f8a9b0
Create Date: 2026-12-02

新增三张表，不重建任何既有表：

* ``save_binding_records``：四层身份（文件/存档/运行时/任职）的匹配结论与证据；
* ``transfer_evidence_records``：独立交易证据，只追加，不覆盖；
* ``reconstructed_transfer_events``：有证据支持的历史转会事件，与合同事件严格分离。

金额未知一律 NULL；不得用合同开始日期代替成交日期。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d6e7f8a9b0c1"
down_revision = "c5d6e7f8a9b0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "save_binding_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="none"),
        sa.Column("logical_key", sa.String(length=64)),
        sa.Column("file_key", sa.String(length=64)),
        sa.Column("runtime_key", sa.String(length=64)),
        sa.Column("career_key", sa.String(length=64)),
        sa.Column("source_path_hash", sa.String(length=64)),
        sa.Column("source_file_name", sa.String(length=256)),
        sa.Column("file_sha256", sa.String(length=64)),
        sa.Column("game_build", sa.String(length=64)),
        sa.Column("game_date", sa.String(length=32)),
        sa.Column("manager_name", sa.String(length=128)),
        sa.Column("club_name", sa.String(length=128)),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("reasons_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_save_binding_records_fm_save_id", "save_binding_records", ["fm_save_id"])
    op.create_index("ix_save_binding_logical_key", "save_binding_records", ["logical_key"])
    op.create_index("ix_save_binding_save_observed", "save_binding_records", ["fm_save_id", "observed_at"])

    op.create_table(
        "transfer_evidence_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("transfer_group_key", sa.String(length=160)),
        sa.Column("source", sa.String(length=48), nullable=False),
        sa.Column("player_uid", sa.String(length=64)),
        sa.Column("player_name", sa.String(length=128)),
        sa.Column("from_club_uid", sa.String(length=64)),
        sa.Column("from_club_name", sa.String(length=128)),
        sa.Column("to_club_uid", sa.String(length=64)),
        sa.Column("to_club_name", sa.String(length=128)),
        sa.Column("event_date", sa.Date()),
        sa.Column("fee_amount", sa.Float()),
        sa.Column("fee_currency", sa.String(length=8)),
        sa.Column("transfer_kind", sa.String(length=32)),
        sa.Column("reference", sa.String(length=256)),
        sa.Column("observed_at", sa.DateTime()),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_transfer_evidence_records_fm_save_id", "transfer_evidence_records", ["fm_save_id"])
    op.create_index("ix_transfer_evidence_save_player", "transfer_evidence_records", ["fm_save_id", "player_uid"])
    op.create_index("ix_transfer_evidence_group", "transfer_evidence_records", ["fm_save_id", "transfer_group_key"])

    op.create_table(
        "reconstructed_transfer_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("transfer_group_key", sa.String(length=160), nullable=False),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("player_uid", sa.String(length=64)),
        sa.Column("player_name", sa.String(length=128)),
        sa.Column("from_club_uid", sa.String(length=64)),
        sa.Column("from_club_name", sa.String(length=128)),
        sa.Column("to_club_uid", sa.String(length=64)),
        sa.Column("to_club_name", sa.String(length=128)),
        sa.Column("event_date", sa.Date()),
        sa.Column("fee_amount", sa.Float()),
        sa.Column("fee_currency", sa.String(length=8)),
        sa.Column("verification_status", sa.String(length=24), nullable=False),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="low"),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("reasons_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("contract_event_keys_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "dedupe_key", name="uq_reconstructed_transfer_save_dedupe"),
    )
    op.create_index("ix_reconstructed_transfer_events_fm_save_id", "reconstructed_transfer_events", ["fm_save_id"])
    op.create_index("ix_reconstructed_transfer_save_date", "reconstructed_transfer_events", ["fm_save_id", "event_date"])
    op.create_index("ix_reconstructed_transfer_save_type", "reconstructed_transfer_events", ["fm_save_id", "event_type"])


def downgrade() -> None:
    op.drop_table("reconstructed_transfer_events")
    op.drop_table("transfer_evidence_records")
    op.drop_table("save_binding_records")
