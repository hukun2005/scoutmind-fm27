"""V4.5.2 游戏内转会历史直采

Revision ID: b7c8d9e0f1a2
Revises: d6e7f8a9b0c1
Create Date: 2026-12-02

新增四张采集专用表，不重建任何既有表：

* ``game_transfer_capture_sessions``：一次采集会话（存档 + 作用域 + 赛季/窗口）；
* ``game_transfer_capture_pages``：页面级证据（截图哈希、OCR 原文、页面指纹）；
* ``game_transfer_capture_rows``：页面中的转会候选（保留 OCR 原文与置信度）；
* ``game_transfer_capture_checkpoints``：断点与幂等重试。

真实交易仍写入既有 ``transfer_history``；独立证据仍写入 ``transfer_evidence_records``；
还原事件仍写入 ``reconstructed_transfer_events``。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b7c8d9e0f1a2"
down_revision = "d6e7f8a9b0c1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "game_transfer_capture_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("session_key", sa.String(length=96), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False, server_default="club"),
        sa.Column("scope_ref", sa.String(length=128)),
        sa.Column("season", sa.String(length=16)),
        sa.Column("window", sa.String(length=16)),
        sa.Column("game_date", sa.Date()),
        sa.Column("game_build", sa.String(length=64)),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
        sa.Column("parser_version", sa.String(length=48), nullable=False),
        sa.Column("pages_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pages_captured", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pages_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_verified", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_partial", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_low", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_rejected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("coverage_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("notes_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fm_save_id", "session_key", name="uq_game_transfer_session_key"),
    )
    op.create_index(
        "ix_game_transfer_session_save_status",
        "game_transfer_capture_sessions",
        ["fm_save_id", "status"],
    )

    op.create_table(
        "game_transfer_capture_pages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("game_transfer_capture_sessions.id"),
            nullable=False,
        ),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("page_key", sa.String(length=160), nullable=False),
        sa.Column("page_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("season", sa.String(length=16)),
        sa.Column("window", sa.String(length=16)),
        sa.Column("scope", sa.String(length=16), nullable=False, server_default="club"),
        sa.Column("scope_ref", sa.String(length=128)),
        sa.Column("page_title", sa.String(length=256)),
        sa.Column("page_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("page_type", sa.String(length=32)),
        sa.Column("detection_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("screenshot_path", sa.String(length=512)),
        sa.Column("screenshot_sha256", sa.String(length=64)),
        sa.Column("ocr_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("ocr_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("rows_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="captured"),
        sa.Column("parser_version", sa.String(length=48), nullable=False),
        sa.Column("captured_at", sa.DateTime(), nullable=False),
        sa.Column("notes_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("session_id", "page_key", name="uq_game_transfer_page_key"),
    )
    op.create_index(
        "ix_game_transfer_page_session",
        "game_transfer_capture_pages",
        ["session_id", "page_index"],
    )
    op.create_index(
        "ix_game_transfer_capture_pages_screenshot_sha256",
        "game_transfer_capture_pages",
        ["screenshot_sha256"],
    )

    op.create_table(
        "game_transfer_capture_rows",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("game_transfer_capture_sessions.id"),
            nullable=False,
        ),
        sa.Column(
            "page_id",
            sa.Integer(),
            sa.ForeignKey("game_transfer_capture_pages.id"),
            nullable=False,
        ),
        sa.Column("fm_save_id", sa.Integer(), sa.ForeignKey("fm_saves.id"), nullable=False),
        sa.Column("row_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("player_name", sa.String(length=128)),
        sa.Column("player_uid", sa.String(length=64)),
        sa.Column("from_club_name", sa.String(length=128)),
        sa.Column("from_club_uid", sa.String(length=64)),
        sa.Column("to_club_name", sa.String(length=128)),
        sa.Column("to_club_uid", sa.String(length=64)),
        sa.Column("transfer_date", sa.Date()),
        sa.Column("fee_raw", sa.String(length=128)),
        sa.Column("fee_amount", sa.Float()),
        sa.Column("fee_currency", sa.String(length=8)),
        sa.Column("potential_fee_raw", sa.String(length=128)),
        sa.Column("potential_fee_amount", sa.Float()),
        sa.Column("transfer_type", sa.String(length=24), nullable=False, server_default="unknown"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="unknown"),
        sa.Column("direction", sa.String(length=8)),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="LOW"),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="LOW"),
        sa.Column("dedupe_key", sa.String(length=200), nullable=False),
        sa.Column("raw_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("reasons_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("page_id", "row_index", name="uq_game_transfer_row_page_index"),
    )
    op.create_index("ix_game_transfer_row_session", "game_transfer_capture_rows", ["session_id"])
    op.create_index(
        "ix_game_transfer_row_save_date",
        "game_transfer_capture_rows",
        ["fm_save_id", "transfer_date"],
    )
    op.create_index("ix_game_transfer_row_dedupe", "game_transfer_capture_rows", ["dedupe_key"])
    op.create_index("ix_game_transfer_row_player_uid", "game_transfer_capture_rows", ["player_uid"])

    op.create_table(
        "game_transfer_capture_checkpoints",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("game_transfer_capture_sessions.id"),
            nullable=False,
        ),
        sa.Column("item_key", sa.String(length=200), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False, server_default="page"),
        sa.Column("target", sa.String(length=256)),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(length=512)),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("session_id", "item_key", name="uq_game_transfer_checkpoint_item"),
    )
    op.create_index(
        "ix_game_transfer_checkpoint_session",
        "game_transfer_capture_checkpoints",
        ["session_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_game_transfer_checkpoint_session", table_name="game_transfer_capture_checkpoints")
    op.drop_table("game_transfer_capture_checkpoints")
    op.drop_index("ix_game_transfer_row_player_uid", table_name="game_transfer_capture_rows")
    op.drop_index("ix_game_transfer_row_dedupe", table_name="game_transfer_capture_rows")
    op.drop_index("ix_game_transfer_row_save_date", table_name="game_transfer_capture_rows")
    op.drop_index("ix_game_transfer_row_session", table_name="game_transfer_capture_rows")
    op.drop_table("game_transfer_capture_rows")
    op.drop_index(
        "ix_game_transfer_capture_pages_screenshot_sha256", table_name="game_transfer_capture_pages"
    )
    op.drop_index("ix_game_transfer_page_session", table_name="game_transfer_capture_pages")
    op.drop_table("game_transfer_capture_pages")
    op.drop_index("ix_game_transfer_session_save_status", table_name="game_transfer_capture_sessions")
    op.drop_table("game_transfer_capture_sessions")
