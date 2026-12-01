"""V4.5.0 real save snapshots and contract events

Revision ID: c5d6e7f8a9b0
Revises: b4c5d6e7f8a9
Create Date: 2026-12-02

新增两张表，不重建任何既有表：

* ``save_snapshots``：通过一致性校验的存档磁盘快照元数据（哈希、大小、时间）；
* ``contract_events``：由合同链/独立证据派生的球员事件，与 ``transfer_history`` 严格分离。

金额未知一律 NULL；合同链不写 ``fee_amount``。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c5d6e7f8a9b0"
down_revision = "b4c5d6e7f8a9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "save_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id")),
        sa.Column("source_path_hash", sa.String(length=64), nullable=False),
        sa.Column("source_file_name", sa.String(length=256)),
        sa.Column("source_size_bytes", sa.BigInteger()),
        sa.Column("source_modified_at", sa.DateTime()),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("consistency_status", sa.String(length=16), nullable=False, server_default="verified"),
        sa.Column("reason", sa.String(length=32)),
        sa.Column("game_build", sa.String(length=64)),
        sa.Column("game_date", sa.Date()),
        sa.Column("manifest_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("taken_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_save_snapshots_fm_save_id", "save_snapshots", ["fm_save_id"])
    op.create_index("ix_save_snapshots_sha256", "save_snapshots", ["sha256"])
    op.create_index("ix_save_snapshot_save_taken", "save_snapshots", ["fm_save_id", "taken_at"])

    op.create_table(
        "contract_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("save_snapshot_id", sa.Integer(), sa.ForeignKey("save_snapshots.id")),
        sa.Column("player_uid", sa.String(length=64)),
        sa.Column("player_name", sa.String(length=128)),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("event_category", sa.String(length=16), nullable=False),
        sa.Column("from_club_uid", sa.String(length=64)),
        sa.Column("from_club_name", sa.String(length=128)),
        sa.Column("to_club_uid", sa.String(length=64)),
        sa.Column("to_club_name", sa.String(length=128)),
        sa.Column("event_date", sa.Date()),
        sa.Column("contract_start", sa.Date()),
        sa.Column("contract_end", sa.Date()),
        sa.Column("contract_kind", sa.String(length=64)),
        sa.Column("wage", sa.Float()),
        sa.Column("currency", sa.String(length=8)),
        sa.Column("clauses_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("fee_amount", sa.Float()),
        sa.Column("fee_currency", sa.String(length=8)),
        sa.Column("evidence_source", sa.String(length=48), nullable=False),
        sa.Column("derivation_rule", sa.String(length=256)),
        sa.Column("verification_status", sa.String(length=24), nullable=False),
        sa.Column("chain_index", sa.Integer()),
        sa.Column("raw_record_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("reasons_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "dedupe_key", name="uq_contract_event_save_dedupe"),
    )
    op.create_index("ix_contract_events_fm_save_id", "contract_events", ["fm_save_id"])
    op.create_index("ix_contract_events_save_snapshot_id", "contract_events", ["save_snapshot_id"])
    op.create_index("ix_contract_event_save_player", "contract_events", ["fm_save_id", "player_uid"])
    op.create_index("ix_contract_event_save_type", "contract_events", ["fm_save_id", "event_type"])
    op.create_index("ix_contract_event_save_date", "contract_events", ["fm_save_id", "event_date"])


def downgrade() -> None:
    op.drop_table("contract_events")
    op.drop_table("save_snapshots")
