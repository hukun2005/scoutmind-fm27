"""采集结果落库：原始证据、候选行、独立证据、交易账本与还原事件。

复用 V4.5.1 已有结构：

* ``game_transfer_capture_*``：本次新增的采集会话/页面/行/断点；
* ``transfer_evidence_records``：一条独立证据（来源 = 游戏内转会页）；
* ``transfer_history``：通过 ``import_transfer_rows`` 写入真实交易账本；
* ``reconstructed_transfer_events``：证据还原事件（与合同链事件分离）。

幂等：页面按 ``(session, page_key)`` 唯一；行按 ``(page, row_index)`` 唯一；
交易账本按 ``source_record_id = dedupe_key`` 唯一。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import (
    FmSave,
    GameTransferCapturePage,
    GameTransferCaptureRow,
    GameTransferCaptureSession,
)
from ..reconstruction_store import record_evidence
from ..transfer_reconstruction import (
    EvidenceSource,
    HistoricalTransferReconstructionEngine,
    TransferEvidence,
)
from .models import CapturedPage, Confidence, ParsedTransferRow, VerificationStatus
from .validator import validate_rows

SERVICE_VERSION = "game-transfer-import/v1"
SOURCE_NAME = "FM27_GAME_UI"


def _utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def dedupe_key(save_id: int, row: ParsedTransferRow) -> str:
    payload = f"{save_id}|{row.identity_key}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:48]


def ensure_session(
    db: Session,
    *,
    save: FmSave,
    session_key: str,
    parser_version: str,
    scope: str = "club",
    scope_ref: str | None = None,
    season: str | None = None,
    window: str | None = None,
    game_date=None,
    game_build: str | None = None,
) -> GameTransferCaptureSession:
    existing = db.scalar(
        select(GameTransferCaptureSession).where(
            GameTransferCaptureSession.fm_save_id == save.id,
            GameTransferCaptureSession.session_key == session_key,
        )
    )
    if existing is not None:
        return existing
    session = GameTransferCaptureSession(
        fm_save_id=save.id,
        session_key=session_key,
        scope=scope,
        scope_ref=scope_ref,
        season=season,
        window=window,
        game_date=game_date,
        game_build=game_build,
        status="open",
        parser_version=parser_version,
        started_at=_utc(None),
    )
    db.add(session)
    db.flush()
    return session


def persist_page(
    db: Session,
    *,
    save: FmSave,
    session: GameTransferCaptureSession,
    captured: CapturedPage,
) -> GameTransferCapturePage:
    existing = db.scalar(
        select(GameTransferCapturePage).where(
            GameTransferCapturePage.session_id == session.id,
            GameTransferCapturePage.page_key == captured.page_key,
        )
    )
    if existing is not None:
        return existing
    page = GameTransferCapturePage(
        session_id=session.id,
        fm_save_id=save.id,
        page_key=captured.page_key,
        page_index=captured.page_index,
        season=captured.meta.season,
        window=captured.meta.window,
        scope=captured.meta.scope,
        scope_ref=captured.meta.scope_ref,
        page_title=captured.meta.page_title,
        page_fingerprint=captured.page_fingerprint,
        page_type=captured.detection.page_type.value,
        detection_json=json.dumps(captured.detection.to_dict(), ensure_ascii=False),
        screenshot_path=captured.screenshot_path,
        screenshot_sha256=captured.screenshot_sha256,
        ocr_text=captured.ocr_text,
        ocr_json=json.dumps([line.to_dict() for line in captured.ocr_lines], ensure_ascii=False),
        rows_count=len(captured.rows),
        status=captured.status,
        parser_version=captured.parser_version,
        captured_at=_utc(captured.captured_at),
        notes_json=json.dumps(list(captured.notes), ensure_ascii=False),
    )
    db.add(page)
    db.flush()

    for row in captured.rows:
        db.add(
            GameTransferCaptureRow(
                session_id=session.id,
                page_id=page.id,
                fm_save_id=save.id,
                row_index=row.row_index,
                player_name=row.player_name,
                player_uid=row.player_uid,
                from_club_name=row.from_club_name,
                from_club_uid=row.from_club_uid,
                to_club_name=row.to_club_name,
                to_club_uid=row.to_club_uid,
                transfer_date=row.transfer_date,
                fee_raw=row.fee_raw,
                fee_amount=row.fee_amount,
                fee_currency=row.fee_currency,
                potential_fee_raw=row.potential_fee_raw,
                potential_fee_amount=row.potential_fee_amount,
                transfer_type=row.transfer_type,
                status=row.status,
                direction=row.direction,
                confidence=row.confidence,
                verification_status=row.verification_status,
                dedupe_key=dedupe_key(save.id, row),
                raw_json=json.dumps(row.to_dict(), ensure_ascii=False),
                reasons_json=json.dumps(list(row.reasons), ensure_ascii=False),
            )
        )
    db.flush()
    _refresh_session_counts(db, session, captured)
    return page


def _refresh_session_counts(db: Session, session: GameTransferCaptureSession, captured: CapturedPage) -> None:
    rows = list(
        db.scalars(
            select(GameTransferCaptureRow).where(GameTransferCaptureRow.session_id == session.id)
        )
    )
    validation = validate_rows_rows(rows)
    session.pages_captured = int(session.pages_captured or 0) + 1
    session.rows_total = len(rows)
    session.rows_verified = validation["verified"]
    session.rows_partial = validation["partial"]
    session.rows_low = validation["low"]
    session.rows_rejected = validation["rejected"]


def validate_rows_rows(rows: Iterable[GameTransferCaptureRow]) -> dict[str, int]:
    counts = {"verified": 0, "partial": 0, "low": 0, "rejected": 0}
    for row in rows:
        if row.verification_status == VerificationStatus.VERIFIED.value:
            counts["verified"] += 1
        elif row.verification_status == VerificationStatus.PARTIALLY_VERIFIED.value:
            counts["partial"] += 1
        elif row.verification_status == VerificationStatus.REJECTED.value:
            counts["rejected"] += 1
        else:
            counts["low"] += 1
    return counts


def to_evidence(save_id: int, captured: CapturedPage, row: ParsedTransferRow) -> TransferEvidence:
    """把候选行转成独立证据；保留截图哈希、页面指纹与原始 OCR。"""

    return TransferEvidence(
        source=EvidenceSource.FM27_TRANSFER_HISTORY.value,
        player_uid=row.player_uid,
        player_name=row.player_name,
        from_club_uid=row.from_club_uid,
        from_club_name=row.from_club_name,
        to_club_uid=row.to_club_uid,
        to_club_name=row.to_club_name,
        event_date=row.transfer_date,
        fee_amount=row.fee_amount,
        fee_currency=row.fee_currency,
        transfer_kind=row.transfer_type,
        reference=f"{captured.page_key}#{row.row_index}",
        observed_at=captured.captured_at,
        raw={
            "save_id": save_id,
            "season": row.season,
            "window": row.window,
            "direction": row.direction,
            "fee_raw": row.fee_raw,
            "potential_fee_raw": row.potential_fee_raw,
            "screenshot_sha256": captured.screenshot_sha256,
            "page_fingerprint": captured.page_fingerprint,
            "page_type": captured.detection.page_type.value,
            "confidence": row.confidence,
            "verification_status": row.verification_status,
            "capture_method": "ocr",
            "parser_version": captured.parser_version,
        },
    )


def verified_rows(rows: Iterable[ParsedTransferRow]) -> list[ParsedTransferRow]:
    return [
        row
        for row in rows
        if row.verification_status
        in {VerificationStatus.VERIFIED.value, VerificationStatus.PARTIALLY_VERIFIED.value}
        and row.player_name
        and row.transfer_date
        and (row.to_club_name or row.from_club_name)
    ]


def import_page_rows(db: Session, *, save: FmSave, captured: CapturedPage) -> dict[str, Any]:
    """把通过校验的行写入真实交易账本，并记录独立证据。"""

    rows = verified_rows(captured.rows)
    evidence = [to_evidence(save.id, captured, row) for row in rows]
    evidence_stats = record_evidence(db, save=save, records=evidence) if evidence else {"inserted": 0, "skipped": 0}

    engine = HistoricalTransferReconstructionEngine()
    result = engine.reconstruct(evidence=evidence, game_date=save.game_date if hasattr(save, "game_date") else None)
    reconstruction = result

    from ..reconstruction_store import persist_reconstruction

    reconstruction_stats = persist_reconstruction(db, save=save, result=reconstruction) if evidence else {
        "events": {"inserted": 0, "skipped": 0, "total": 0},
        "counts": {},
    }

    import_report = _import_transfer_rows(db, save=save, rows=rows)
    return {
        "rows_considered": len(rows),
        "evidence": evidence_stats,
        "reconstruction": reconstruction_stats,
        "transfer_import": import_report,
    }


def _import_transfer_rows(db: Session, *, save: FmSave, rows: list[ParsedTransferRow]) -> dict[str, Any]:
    if not rows:
        return {"imported": 0, "duplicates": 0, "rejected": 0, "total_rows": 0}
    from ...ingestion.transfer_history import import_transfer_rows

    payload: list[dict[str, Any]] = []
    for row in rows:
        if row.status not in {"completed", "agreed"}:
            continue
        if row.fee_amount is not None and not row.fee_currency:
            continue  # 有金额但无币种：不写入，避免错误币种
        payload.append(
            {
                "player_name": row.player_name,
                "transfer_date": row.transfer_date.isoformat() if row.transfer_date else None,
                "status": row.status,
                "transfer_type": row.transfer_type,
                "from_club_name": row.from_club_name,
                "to_club_name": row.to_club_name,
                "base_fee": row.fee_amount,
                "currency": row.fee_currency,
                "source_record_id": dedupe_key(save.id, row),
                "raw": json.dumps(row.to_dict(), ensure_ascii=False),
            }
        )
    if not payload:
        return {"imported": 0, "duplicates": 0, "rejected": 0, "total_rows": 0}
    report = import_transfer_rows(
        db,
        save.id,
        payload,
        source_name=SOURCE_NAME,
        source_kind="game_ui",
    )
    return report.payload()


def update_session_status(
    db: Session,
    session: GameTransferCaptureSession,
    *,
    status: str,
    coverage: dict[str, Any] | None = None,
    notes: Iterable[str] = (),
) -> None:
    session.status = status
    if coverage is not None:
        session.coverage_json = json.dumps(coverage, ensure_ascii=False)
    session.notes_json = json.dumps(list(notes), ensure_ascii=False)
    if status in {"completed", "failed", "blocked"}:
        session.finished_at = _utc(None)
    db.flush()


__all__ = [
    "SERVICE_VERSION",
    "SOURCE_NAME",
    "dedupe_key",
    "ensure_session",
    "import_page_rows",
    "persist_page",
    "to_evidence",
    "update_session_status",
    "verified_rows",
]
