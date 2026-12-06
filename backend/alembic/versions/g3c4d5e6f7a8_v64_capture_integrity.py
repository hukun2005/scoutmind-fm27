"""V6.4 capture integrity: incremental/cumulative counters + monitor status

Revision ID: g3c4d5e6f7a8
Revises: f2a3b4c5d6e7
Create Date: 2026-12-07

Extends ``capture_health`` with the fields required to prove capture integrity
(任务书 §4.5 / §五):

* incremental per-scan counters (discovered/created/existing/isolated/failed);
* cumulative saved/completed counts computed from real rows (never reset by rescans);
* no-ID isolated count, DB write failure count, consecutive failures;
* ``monitor_status`` (HEALTHY/DEGRADED/STALE/FAILED/STOPPED/UNKNOWN),
  ``game_date`` and ``last_error_at``.

Purely additive: all existing columns and rows are preserved.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "g3c4d5e6f7a8"
down_revision = "f2a3b4c5d6e7"
branch_labels = None
depends_on = None

_INT_COLUMNS = (
    "incremental_discovered_count",
    "incremental_created_count",
    "incremental_existing_count",
    "incremental_isolated_count",
    "incremental_failed_count",
    "cumulative_saved_count",
    "cumulative_completed_count",
    "no_id_count",
    "write_failed_count",
    "consecutive_failures",
)


def upgrade() -> None:
    with op.batch_alter_table("capture_health") as batch:
        batch.add_column(sa.Column("game_date", sa.Date(), nullable=True))
        for name in _INT_COLUMNS:
            batch.add_column(
                sa.Column(name, sa.Integer(), nullable=False, server_default="0")
            )
        batch.add_column(
            sa.Column(
                "monitor_status",
                sa.String(length=16),
                nullable=False,
                server_default="UNKNOWN",
            )
        )
        batch.add_column(sa.Column("last_error_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("capture_health") as batch:
        batch.drop_column("last_error_at")
        batch.drop_column("monitor_status")
        for name in reversed(_INT_COLUMNS):
            batch.drop_column(name)
        batch.drop_column("game_date")
