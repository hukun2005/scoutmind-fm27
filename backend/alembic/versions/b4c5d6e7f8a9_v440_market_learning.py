"""V4.4.0 global transfer market learning

Revision ID: b4c5d6e7f8a9
Revises: f3a4b5c6d7e8
Create Date: 2026-12-01

新增学习层表，不重建任何既有表：

* ``transfer_windows``：赛季窗口（SUMMER/WINTER/UNKNOWN），起止日期可空；
* ``global_market_coverage``：按窗口/国家/联赛/俱乐部的覆盖统计；
* ``transfer_clauses``：结构化条款（与 ``transfer_fee_components`` 并存）；
* ``recruitment_budget_snapshots``：预算快照，未知保持 NULL；
* ``recruitment_recommendations``：有限预算推荐结果；
* ``transfer_proposals``：多结构交易方案；
* ``learning_evaluations``：学习评估。

所有表都带 ``fm_save_id`` 并按存档隔离；金额未知一律 NULL。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b4c5d6e7f8a9"
down_revision = "f3a4b5c6d7e8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "transfer_windows",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("season_id", sa.String(length=16), nullable=False),
        sa.Column("window_type", sa.String(length=8), nullable=False),
        sa.Column("start_date", sa.Date()),
        sa.Column("end_date", sa.Date()),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="derived"),
        sa.Column("coverage_status", sa.String(length=16), nullable=False, server_default="NOT_SCANNED"),
        sa.Column("scan_status", sa.String(length=16), nullable=False, server_default="NOT_STARTED"),
        sa.Column("last_scanned_at", sa.DateTime()),
        sa.Column("anchor_game_date", sa.Date()),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "season_id", "window_type", name="uq_transfer_window_save_season_type"),
    )
    op.create_index("ix_transfer_windows_fm_save_id", "transfer_windows", ["fm_save_id"])
    op.create_index("ix_transfer_window_save_status", "transfer_windows", ["fm_save_id", "scan_status"])

    op.create_table(
        "global_market_coverage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("scope_key", sa.String(length=160), nullable=False),
        sa.Column("country_id", sa.String(length=64)),
        sa.Column("league_id", sa.String(length=64)),
        sa.Column("club_id", sa.Integer(), sa.ForeignKey("clubs.id")),
        sa.Column("season_id", sa.String(length=16), nullable=False),
        sa.Column("transfer_window_id", sa.Integer(), sa.ForeignKey("transfer_windows.id")),
        sa.Column("discovered_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("captured_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("verified_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("coverage_status", sa.String(length=16), nullable=False, server_default="NOT_SCANNED"),
        sa.Column("source", sa.String(length=32)),
        sa.Column("last_scanned_at", sa.DateTime()),
        sa.Column("detail_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "scope_key", name="uq_coverage_save_scope"),
    )
    op.create_index("ix_global_market_coverage_fm_save_id", "global_market_coverage", ["fm_save_id"])
    op.create_index("ix_global_market_coverage_club_id", "global_market_coverage", ["club_id"])
    op.create_index(
        "ix_coverage_save_window_status",
        "global_market_coverage",
        ["fm_save_id", "transfer_window_id", "coverage_status"],
    )

    op.create_table(
        "transfer_clauses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("transfer_id", sa.Integer(), sa.ForeignKey("transfer_history.id")),
        sa.Column("clause_type", sa.String(length=32), nullable=False),
        sa.Column("amount", sa.Float()),
        sa.Column("currency", sa.String(length=8)),
        sa.Column("percentage", sa.Float()),
        sa.Column("trigger_condition", sa.String(length=256)),
        sa.Column("payment_due_date", sa.Date()),
        sa.Column("payment_schedule", sa.Text()),
        sa.Column("mandatory", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("conditional", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.Float()),
        sa.Column("verification_status", sa.String(length=16), nullable=False, server_default="UNKNOWN"),
        sa.Column("raw_value", sa.Text()),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "dedupe_key", name="uq_transfer_clause_dedupe"),
    )
    op.create_index("ix_transfer_clauses_fm_save_id", "transfer_clauses", ["fm_save_id"])
    op.create_index("ix_transfer_clauses_transfer_id", "transfer_clauses", ["transfer_id"])
    op.create_index("ix_transfer_clause_save_transfer", "transfer_clauses", ["fm_save_id", "transfer_id"])
    op.create_index("ix_transfer_clause_save_type", "transfer_clauses", ["fm_save_id", "clause_type"])

    op.create_table(
        "recruitment_budget_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="EUR"),
        sa.Column("total_budget", sa.Float()),
        sa.Column("committed_immediate", sa.Float()),
        sa.Column("available_total", sa.Float()),
        sa.Column("wage_budget", sa.Float()),
        sa.Column("game_date", sa.Date()),
        sa.Column("source", sa.String(length=24), nullable=False, server_default="user_input"),
        sa.Column("is_user_input", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="user_provided"),
        sa.Column("detail_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_recruitment_budget_snapshots_fm_save_id", "recruitment_budget_snapshots", ["fm_save_id"])
    op.create_index("ix_budget_snapshot_save_time", "recruitment_budget_snapshots", ["fm_save_id", "created_at"])

    op.create_table(
        "recruitment_recommendations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("player_instance_id", sa.Integer(), sa.ForeignKey("player_instances.id"), nullable=False),
        sa.Column("target_club_id", sa.Integer(), sa.ForeignKey("clubs.id")),
        sa.Column("position_group", sa.String(length=16)),
        sa.Column("age", sa.Integer()),
        sa.Column("ca", sa.Integer()),
        sa.Column("pa", sa.Integer()),
        sa.Column("estimated_fixed_fee", sa.Float()),
        sa.Column("currency", sa.String(length=8)),
        sa.Column("wage_estimate", sa.Float()),
        sa.Column("transaction_difficulty", sa.String(length=16), nullable=False, server_default="UNKNOWN"),
        sa.Column("recommended_structure", sa.String(length=24), nullable=False, server_default="PERMANENT"),
        sa.Column("budget_pressure", sa.String(length=16), nullable=False, server_default="UNKNOWN"),
        sa.Column("score", sa.Float()),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="UNKNOWN"),
        sa.Column("basis", sa.String(length=32), nullable=False, server_default="market_knowledge"),
        sa.Column("reasons_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("risks_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("algorithm_version", sa.String(length=32), nullable=False, server_default="v4.4.3"),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "dedupe_key", name="uq_recruitment_rec_save_dedupe"),
    )
    op.create_index("ix_recruitment_recommendations_fm_save_id", "recruitment_recommendations", ["fm_save_id"])
    op.create_index(
        "ix_recruitment_recommendations_player_instance_id", "recruitment_recommendations", ["player_instance_id"]
    )
    op.create_index("ix_recruitment_rec_save_score", "recruitment_recommendations", ["fm_save_id", "score"])

    op.create_table(
        "transfer_proposals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("player_instance_id", sa.Integer(), sa.ForeignKey("player_instances.id"), nullable=False),
        sa.Column("target_club_id", sa.Integer(), sa.ForeignKey("clubs.id")),
        sa.Column("structure_type", sa.String(length=24), nullable=False),
        sa.Column("upfront_fee", sa.Float()),
        sa.Column("fixed_fee", sa.Float()),
        sa.Column("installments_total", sa.Float()),
        sa.Column("future_certain_amount", sa.Float()),
        sa.Column("conditional_amount", sa.Float()),
        sa.Column("potential_amount", sa.Float()),
        sa.Column("wage_cost", sa.Float()),
        sa.Column("currency", sa.String(length=8)),
        sa.Column("budget_pressure", sa.String(length=16), nullable=False, server_default="UNKNOWN"),
        sa.Column("evidence_support", sa.String(length=16), nullable=False, server_default="NONE"),
        sa.Column("negotiation_difficulty", sa.String(length=16), nullable=False, server_default="UNKNOWN"),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="INFERRED"),
        sa.Column("risks_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("basis_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "dedupe_key", name="uq_transfer_proposal_save_dedupe"),
    )
    op.create_index("ix_transfer_proposals_fm_save_id", "transfer_proposals", ["fm_save_id"])
    op.create_index("ix_transfer_proposals_player_instance_id", "transfer_proposals", ["player_instance_id"])
    op.create_index("ix_transfer_proposal_save_player", "transfer_proposals", ["fm_save_id", "player_instance_id"])

    op.create_table(
        "learning_evaluations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("evaluation_type", sa.String(length=32), nullable=False),
        sa.Column("algorithm_version", sa.String(length=32), nullable=False, server_default="v4.4.2"),
        sa.Column("sample_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="INSUFFICIENT_SAMPLE"),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="none"),
        sa.Column("metrics_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("window_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("notes", sa.String(length=512)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_learning_evaluations_fm_save_id", "learning_evaluations", ["fm_save_id"])
    op.create_index("ix_learning_evaluation_save_time", "learning_evaluations", ["fm_save_id", "created_at"])
    op.create_index("ix_learning_evaluation_save_type", "learning_evaluations", ["fm_save_id", "evaluation_type"])


def downgrade() -> None:
    for table in (
        "learning_evaluations",
        "transfer_proposals",
        "recruitment_recommendations",
        "recruitment_budget_snapshots",
        "transfer_clauses",
        "global_market_coverage",
        "transfer_windows",
    ):
        op.drop_table(table)
