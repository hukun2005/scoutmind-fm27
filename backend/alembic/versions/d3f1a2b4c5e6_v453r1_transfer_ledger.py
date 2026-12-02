"""V4.5.3-R1 历史转会账本与完整条款库

Revision ID: d3f1a2b4c5e6
Revises: c8d9e0f1a2b3
Create Date: 2026-12-02

新增：

* ``transfer_history`` 的原始账本字段（player_uid / 双方 club_uid / 原始状态码 /
  分区 schema / terms_status / verification_status / learning_eligible）；
* ``transfer_clause_outcomes``：条款触发与支付结果（未知保持 NULL）；
* ``transfer_payment_installments``：逐期付款；
* ``transfer_ledger_runs``：每次账本运行的覆盖率审计。

不重建任何既有表；未读取字段保持 NULL。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d3f1a2b4c5e6"
down_revision = "c8d9e0f1a2b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("transfer_history") as batch:
        batch.add_column(sa.Column("player_uid", sa.String(length=64)))
        batch.add_column(sa.Column("from_club_uid", sa.String(length=64)))
        batch.add_column(sa.Column("to_club_uid", sa.String(length=64)))
        batch.add_column(sa.Column("raw_status_code", sa.Integer()))
        batch.add_column(sa.Column("record_kind", sa.Integer()))
        batch.add_column(sa.Column("section_schema", sa.Integer()))
        batch.add_column(sa.Column("game_date", sa.Date()))
        batch.add_column(sa.Column("terms_status", sa.String(length=24)))
        batch.add_column(
            sa.Column(
                "verification_status",
                sa.String(length=24),
                nullable=False,
                server_default="UNVERIFIED",
            )
        )
        batch.add_column(
            sa.Column(
                "learning_eligible",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
    op.create_index("ix_transfer_history_player_uid", "transfer_history", ["player_uid"])

    op.create_table(
        "transfer_clause_outcomes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("clause_id", sa.Integer(), sa.ForeignKey("transfer_clauses.id")),
        sa.Column("transfer_id", sa.Integer(), sa.ForeignKey("transfer_history.id")),
        sa.Column("trigger_status", sa.String(length=24), nullable=False, server_default="UNKNOWN"),
        sa.Column("payment_status", sa.String(length=24), nullable=False, server_default="UNKNOWN"),
        sa.Column("triggered_at", sa.Date()),
        sa.Column("paid_amount", sa.Float()),
        sa.Column("currency", sa.String(length=8)),
        sa.Column("source_record_id", sa.String(length=64)),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "dedupe_key", name="uq_clause_outcome_save_dedupe"),
    )
    op.create_index(
        "ix_transfer_clause_outcomes_fm_save_id", "transfer_clause_outcomes", ["fm_save_id"]
    )
    op.create_index(
        "ix_transfer_clause_outcomes_clause_id", "transfer_clause_outcomes", ["clause_id"]
    )
    op.create_index(
        "ix_transfer_clause_outcomes_transfer_id", "transfer_clause_outcomes", ["transfer_id"]
    )
    op.create_index(
        "ix_clause_outcome_save_clause", "transfer_clause_outcomes", ["fm_save_id", "clause_id"]
    )

    op.create_table(
        "transfer_payment_installments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("transfer_id", sa.Integer(), sa.ForeignKey("transfer_history.id")),
        sa.Column("clause_id", sa.Integer(), sa.ForeignKey("transfer_clauses.id")),
        sa.Column("installment_index", sa.Integer(), nullable=False),
        sa.Column("installment_count", sa.Integer()),
        sa.Column("interval_months", sa.Integer()),
        sa.Column("amount", sa.Float()),
        sa.Column("currency", sa.String(length=8)),
        sa.Column("due_date", sa.Date()),
        sa.Column("paid_amount", sa.Float()),
        sa.Column("paid_date", sa.Date()),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="UNKNOWN"),
        sa.Column("schedule_basis", sa.String(length=24), nullable=False, server_default="STORED"),
        sa.Column("source_record_id", sa.String(length=64)),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "dedupe_key", name="uq_installment_save_dedupe"),
    )
    op.create_index(
        "ix_transfer_payment_installments_fm_save_id", "transfer_payment_installments", ["fm_save_id"]
    )
    op.create_index(
        "ix_transfer_payment_installments_transfer_id", "transfer_payment_installments", ["transfer_id"]
    )
    op.create_index(
        "ix_transfer_payment_installments_clause_id", "transfer_payment_installments", ["clause_id"]
    )
    op.create_index(
        "ix_installment_save_transfer", "transfer_payment_installments", ["fm_save_id", "transfer_id"]
    )

    op.create_table(
        "transfer_ledger_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("run_key", sa.String(length=64), nullable=False),
        sa.Column("save_scope_key", sa.String(length=64)),
        sa.Column("game_build", sa.String(length=64)),
        sa.Column("game_date", sa.Date()),
        sa.Column("section_schema", sa.Integer()),
        sa.Column("rows_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_parsed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_completed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_pending", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_other", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("transactions_verified", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("transactions_partial", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("transactions_unverified", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("clauses_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("installments_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("coverage_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="COMPLETED"),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "run_key", name="uq_ledger_run_save_key"),
    )
    op.create_index("ix_transfer_ledger_runs_fm_save_id", "transfer_ledger_runs", ["fm_save_id"])
    op.create_index("ix_ledger_run_save_time", "transfer_ledger_runs", ["fm_save_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_ledger_run_save_time", table_name="transfer_ledger_runs")
    op.drop_index("ix_transfer_ledger_runs_fm_save_id", table_name="transfer_ledger_runs")
    op.drop_table("transfer_ledger_runs")

    op.drop_index("ix_installment_save_transfer", table_name="transfer_payment_installments")
    op.drop_index(
        "ix_transfer_payment_installments_clause_id", table_name="transfer_payment_installments"
    )
    op.drop_index(
        "ix_transfer_payment_installments_transfer_id", table_name="transfer_payment_installments"
    )
    op.drop_index(
        "ix_transfer_payment_installments_fm_save_id", table_name="transfer_payment_installments"
    )
    op.drop_table("transfer_payment_installments")

    op.drop_index("ix_clause_outcome_save_clause", table_name="transfer_clause_outcomes")
    op.drop_index(
        "ix_transfer_clause_outcomes_transfer_id", table_name="transfer_clause_outcomes"
    )
    op.drop_index("ix_transfer_clause_outcomes_clause_id", table_name="transfer_clause_outcomes")
    op.drop_index("ix_transfer_clause_outcomes_fm_save_id", table_name="transfer_clause_outcomes")
    op.drop_table("transfer_clause_outcomes")

    op.drop_index("ix_transfer_history_player_uid", table_name="transfer_history")
    with op.batch_alter_table("transfer_history") as batch:
        batch.drop_column("learning_eligible")
        batch.drop_column("verification_status")
        batch.drop_column("terms_status")
        batch.drop_column("game_date")
        batch.drop_column("section_schema")
        batch.drop_column("record_kind")
        batch.drop_column("raw_status_code")
        batch.drop_column("to_club_uid")
        batch.drop_column("from_club_uid")
        batch.drop_column("player_uid")
