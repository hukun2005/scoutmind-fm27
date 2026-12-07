"""V6.5.1 lossless transfer evidence (raw row bytes + clause block + reprocess runs)

Revision ID: h4d5e6f7a8b9
Revises: g3c4d5e6f7a8
Create Date: 2026-12-07

Additive only:

* ``raw_transfer_observations`` 增加无损原始证据列（分区/序号/偏移/长度/
  Base64 原始行字节/schema/条款块字节及偏移长度哈希/解析器版本/重解析计数）；
* 新建 ``transfer_reprocess_runs``，保存每次从永久账本重新解析的结果，
  新旧结果并存，不覆盖原始证据。

不删除、不重写任何既有列或数据。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "h4d5e6f7a8b9"
down_revision = "g3c4d5e6f7a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("raw_transfer_observations") as batch:
        batch.add_column(sa.Column("section_name", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("row_ordinal", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("row_offset", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("row_length", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("row_bytes_b64", sa.Text(), nullable=True))
        batch.add_column(sa.Column("row_schema", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("clause_block_b64", sa.Text(), nullable=True))
        batch.add_column(sa.Column("clause_block_offset", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("clause_block_length", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("clause_block_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("parser_version", sa.String(length=32), nullable=True))
        batch.add_column(
            sa.Column("reprocess_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(sa.Column("last_reprocessed_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("last_reprocess_status", sa.String(length=24), nullable=True))

    op.create_table(
        "transfer_reprocess_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column(
            "observation_id",
            sa.Integer(),
            sa.ForeignKey("raw_transfer_observations.id"),
            nullable=True,
        ),
        sa.Column("source_record_id", sa.String(length=64), nullable=True),
        sa.Column("parser_version", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("row_sha256", sa.String(length=64), nullable=True),
        sa.Column("fee_raw", sa.BigInteger(), nullable=True),
        sa.Column("fee_state", sa.String(length=24), nullable=True),
        sa.Column("terms_status", sa.String(length=32), nullable=True),
        sa.Column("clause_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("result_json", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_reprocess_save_obs", "transfer_reprocess_runs", ["fm_save_id", "observation_id"]
    )
    op.create_index(
        "ix_reprocess_save_time", "transfer_reprocess_runs", ["fm_save_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_reprocess_save_time", table_name="transfer_reprocess_runs")
    op.drop_index("ix_reprocess_save_obs", table_name="transfer_reprocess_runs")
    op.drop_table("transfer_reprocess_runs")
    with op.batch_alter_table("raw_transfer_observations") as batch:
        batch.drop_column("last_reprocess_status")
        batch.drop_column("last_reprocessed_at")
        batch.drop_column("reprocess_count")
        batch.drop_column("parser_version")
        batch.drop_column("clause_block_hash")
        batch.drop_column("clause_block_length")
        batch.drop_column("clause_block_offset")
        batch.drop_column("clause_block_b64")
        batch.drop_column("row_schema")
        batch.drop_column("row_bytes_b64")
        batch.drop_column("row_length")
        batch.drop_column("row_offset")
        batch.drop_column("row_ordinal")
        batch.drop_column("section_name")
