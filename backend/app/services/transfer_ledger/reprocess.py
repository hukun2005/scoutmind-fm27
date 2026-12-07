"""V6.5.1：从永久原始账本重新解析交易（不依赖原始 FM27 存档）。

设计要点（任务书 §2.3）：

* 只读取 ``raw_transfer_observations.row_bytes_b64``，原始存档可被删除/覆盖；
* 每次重新解析都写一条 ``transfer_reprocess_runs``，新旧结果并存；
* **不覆盖**原始行字节、原始 payload 或已有交易；
* 解析失败记录错误，不猜测字段；
* 可指定新的 ``parser_version``，便于未来新增规则后恢复历史条款。
"""

from __future__ import annotations

import base64
import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..fm27_transfer_forensics.transfer_clause_discovery import discover_clauses
from ..fm27_transfer_forensics.transfer_record_discovery import parse_row_bytes
from ...models import RawTransferObservation, TransferReprocessRun
from ...utils import utcnow
from .extractor import MISSING_REFERENCE, TRANSFER_PARSER_VERSION, _fee_state

STATUS_SUCCESS = "SUCCESS"
STATUS_FAILED = "FAILED"


def _stored_normalized(obs: RawTransferObservation) -> dict[str, object]:
    try:
        payload = json.loads(obs.raw_payload_json or "{}")
    except (TypeError, ValueError):
        return {}
    normalized = payload.get("normalized")
    return normalized if isinstance(normalized, dict) else {}


def reprocess_transfer_observations(
    session: Session,
    fm_save_id: int,
    *,
    parser_version: str | None = None,
    limit: int | None = None,
) -> dict[str, object]:
    """重新解析一个存档的所有无损原始交易行，返回统计与逐条结果摘要。"""

    version = parser_version or TRANSFER_PARSER_VERSION
    query = (
        select(RawTransferObservation)
        .where(
            RawTransferObservation.fm_save_id == fm_save_id,
            RawTransferObservation.row_bytes_b64.is_not(None),
        )
        .order_by(RawTransferObservation.id)
    )
    if limit:
        query = query.limit(limit)
    observations = session.execute(query).scalars().all()

    total = success = failed = clause_total = 0
    mismatched = 0
    samples: list[dict[str, object]] = []
    for obs in observations:
        total += 1
        try:
            row_bytes = base64.b64decode(obs.row_bytes_b64 or "", validate=True)
            stored = _stored_normalized(obs)
            expected_hash = stored.get("row_sha256")
            if not expected_hash:
                # 兼容 V6.5 记录：原始 payload 顶层带 row_sha256。
                payload = json.loads(obs.raw_payload_json or "{}")
                expected_hash = (payload.get("raw_payload") or {}).get("row_sha256")
            actual_hash = hashlib.sha256(row_bytes).hexdigest()
            if expected_hash and actual_hash != expected_hash:
                raise ValueError(
                    f"row hash mismatch: expected {expected_hash}, got {actual_hash}"
                )
            parsed = parse_row_bytes(row_bytes, obs.row_schema)
            fee_state = _fee_state(
                parsed,
                seller_missing=parsed.seller_team_id in (0, MISSING_REFERENCE),
            )
            clauses = discover_clauses(parsed, obs.source_record_id)
            fee_matches = obs.transfer_type == "LOAN" or stored.get("fee_raw") == parsed.fee_raw
            matched = (
                fee_matches
                and stored.get("terms_status") == parsed.terms.status
                and stored.get("clause_count") == len(clauses)
            )
            if not matched:
                mismatched += 1
            clause_total += len(clauses)
            result = {
                "source_record_id": obs.source_record_id,
                "row_sha256": actual_hash,
                "raw_status_code": parsed.status_code,
                "transfer_status": obs.transfer_status,
                "fee_raw": parsed.fee_raw,
                "fee_state": fee_state,
                "transfer_date": str(parsed.transfer_date) if parsed.transfer_date else None,
                "terms_status": parsed.terms.status,
                "terms_error": parsed.terms.error,
                "clause_count": len(clauses),
                "clauses": [
                    {
                        "type": item.clause_type,
                        "amount": item.amount,
                        "percentage": item.percentage,
                        "trigger": item.trigger_condition,
                        "verification": item.verification_status,
                        "raw_value": item.raw_value,
                    }
                    for item in clauses
                ],
                "matched_original": matched,
            }
            session.add(
                TransferReprocessRun(
                    fm_save_id=fm_save_id,
                    observation_id=obs.id,
                    source_record_id=obs.source_record_id,
                    parser_version=version,
                    status=STATUS_SUCCESS,
                    row_sha256=actual_hash,
                    fee_raw=parsed.fee_raw,
                    fee_state=fee_state,
                    terms_status=parsed.terms.status,
                    clause_count=len(clauses),
                    result_json=json.dumps(result, ensure_ascii=False, default=str),
                )
            )
            obs.reprocess_count = (obs.reprocess_count or 0) + 1
            obs.last_reprocessed_at = utcnow()
            obs.last_reprocess_status = STATUS_SUCCESS
            success += 1
            if len(samples) < 5:
                samples.append(result)
        except Exception as exc:  # noqa: BLE001 - 单条失败不中断整批，并留证据
            failed += 1
            session.add(
                TransferReprocessRun(
                    fm_save_id=fm_save_id,
                    observation_id=obs.id,
                    source_record_id=obs.source_record_id,
                    parser_version=version,
                    status=STATUS_FAILED,
                    row_sha256=None,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
            obs.reprocess_count = (obs.reprocess_count or 0) + 1
            obs.last_reprocessed_at = utcnow()
            obs.last_reprocess_status = STATUS_FAILED
    session.flush()
    return {
        "parser_version": version,
        "total": total,
        "success": success,
        "failed": failed,
        "mismatched": mismatched,
        "clause_total": clause_total,
        "samples": samples,
    }
