"""Canonical snapshot selection shared by growth/forecast analyses."""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ImportJob, PlayerInstance, PlayerObservationCanonical, PlayerSnapshot

_ALLOWED = {"resolved", "resolved_auto", "resolved_manual"}


def select_canonical_snapshots(
    session: Session,
    save_id: int,
    instance_id: int,
    *,
    legacy_if_missing: bool = True,
) -> tuple[list[PlayerSnapshot], dict[str, Any]]:
    """Return canonical snapshots (full rows) and governance metadata.

    If no canonical rows exist for the instance and legacy_if_missing is true, the caller gets the
    old last-wins selection but ``legacy_mode=True``/``canonicalization_pending=True`` so callers
    must surface that the data is not governed.
    """
    instance = session.get(PlayerInstance, instance_id)
    if instance is None or instance.fm_save_id != save_id:
        raise ValueError("player not found in this save")
    rows = list(
        session.scalars(
            select(PlayerSnapshot)
            .where(PlayerSnapshot.player_instance_id == instance_id)
            .order_by(PlayerSnapshot.observed_at, PlayerSnapshot.id)
        )
    )
    canonicals = list(
        session.scalars(
            select(PlayerObservationCanonical)
            .where(
                PlayerObservationCanonical.fm_save_id == save_id,
                PlayerObservationCanonical.player_instance_id == instance_id,
            )
            .order_by(PlayerObservationCanonical.id)
        )
    )
    return _assemble(rows, canonicals, legacy_if_missing)


def select_canonical_snapshots_bulk(
    session: Session,
    save_id: int,
    instance_ids: list[int],
    *,
    legacy_if_missing: bool = True,
) -> dict[int, tuple[list[PlayerSnapshot], dict[str, Any]]]:
    """Bulk variant of :func:`select_canonical_snapshots` for analytics boards.

    Loads snapshots and canonical rows for all requested instances in two queries instead of
    two queries per player. The per-instance selection rules are identical to the single-player
    function, so board results keep the same canonical semantics.
    """
    if not instance_ids:
        return {}
    ordered_ids = sorted({int(value) for value in instance_ids})
    rows_by_instance: dict[int, list[PlayerSnapshot]] = {instance_id: [] for instance_id in ordered_ids}
    rows = session.scalars(
        select(PlayerSnapshot)
        .where(PlayerSnapshot.player_instance_id.in_(ordered_ids))
        .order_by(PlayerSnapshot.player_instance_id, PlayerSnapshot.observed_at, PlayerSnapshot.id)
    )
    for row in rows:
        rows_by_instance[row.player_instance_id].append(row)

    canonicals_by_instance: dict[int, list[PlayerObservationCanonical]] = {instance_id: [] for instance_id in ordered_ids}
    canonicals = session.scalars(
        select(PlayerObservationCanonical)
        .where(
            PlayerObservationCanonical.fm_save_id == save_id,
            PlayerObservationCanonical.player_instance_id.in_(ordered_ids),
        )
        .order_by(PlayerObservationCanonical.id)
    )
    for canonical in canonicals:
        canonicals_by_instance[canonical.player_instance_id].append(canonical)

    return {
        instance_id: _assemble(rows_by_instance[instance_id], canonicals_by_instance[instance_id], legacy_if_missing)
        for instance_id in ordered_ids
    }


def _assemble(
    rows: list[PlayerSnapshot],
    canonicals: list[PlayerObservationCanonical],
    legacy_if_missing: bool,
) -> tuple[list[PlayerSnapshot], dict[str, Any]]:
    """Apply canonical selection to already-loaded rows for one player."""
    by_id = {row.id: row for row in rows}
    raw_dates = {row.game_date or row.observed_at.date() for row in rows}
    selected: list[PlayerSnapshot] = []
    excluded = 0
    covered = set()
    for canonical in canonicals:
        covered.add(canonical.game_date)
        if canonical.status not in _ALLOWED or canonical.canonical_snapshot_id is None:
            excluded += 1
            continue
        snapshot = by_id.get(canonical.canonical_snapshot_id)
        if snapshot is None or (snapshot.game_date or snapshot.observed_at.date()) != canonical.game_date:
            excluded += 1
            continue
        selected.append(snapshot)
    pending = len(raw_dates - covered)
    legacy = False
    if not canonicals and legacy_if_missing:
        # Explicit legacy mode: hand the caller the raw rows, but keep one observation per game
        # date (last wins). Same-day rescans are duplicates, not growth points.
        last_by_date: dict[date, PlayerSnapshot] = {}
        for row in rows:
            last_by_date[row.game_date or row.observed_at.date()] = row
        selected = [last_by_date[key] for key in sorted(last_by_date)]
        legacy = True
        pending = len(raw_dates)
    return selected, {
        "raw_snapshot_count": len(rows),
        "canonical_point_count": len(selected),
        "excluded_conflict_count": excluded,
        "pending_canonical_count": pending,
        "legacy_mode": legacy,
        "canonicalization_pending": bool(pending),
    }
