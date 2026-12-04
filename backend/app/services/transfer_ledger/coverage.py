"""覆盖率审计：用户选择范围 → 俱乐部 → 交易 → 条款，逐层统计。

严格遵守：

* 没有条款记录 ≠ 没有条款；
* 不能用候选交易数、球员数或页面数冒充完整转会覆盖率；
* 只有能确认总量的范围才计算“真正完整率”。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from ..fm27_transfer_forensics.constants import status_semantics
from .constants import PARTIALLY_VERIFIED, STATUS_COMPLETED, STATUS_PENDING, VERIFIED
from .extractor import ExtractionResult


@dataclass
class SelectedLeagueTransferCoverageAuditor:
    """对一次提取结果生成覆盖率报告（不修改数据）。"""

    nation_ids: tuple[int, ...] | None = None

    def audit(self, result: ExtractionResult) -> dict[str, object]:
        records = result.records
        buyers = {r.buyer_club_uid for r in records if r.buyer_club_uid}
        sellers = {r.seller_club_uid for r in records if r.seller_club_uid}
        clubs = buyers | sellers

        verified = sum(1 for r in records if r.verification == VERIFIED)
        partial = sum(1 for r in records if r.verification == PARTIALLY_VERIFIED)
        unverified = len(records) - verified - partial
        completed = sum(1 for r in records if r.transaction_status == STATUS_COMPLETED)
        pending = sum(1 for r in records if r.transaction_status == STATUS_PENDING)

        clause_types: Counter[str] = Counter()
        transfer_types: Counter[str] = Counter()
        clause_transactions = 0
        for record in records:
            transfer_types[record.transfer_type] += 1
            if record.clauses:
                clause_transactions += 1
            for clause in record.clauses:
                clause_types[clause.clause_type] += 1
        verified_clubs = {
            club
            for record in records
            if record.verification == VERIFIED
            for club in (record.buyer_club_uid, record.seller_club_uid)
            if club
        }
        partial_reasons: Counter[str] = Counter()
        for record in records:
            if record.verification == PARTIALLY_VERIFIED:
                for reason in record.verification_reasons:
                    partial_reasons[reason] += 1

        states = Counter({key: 0 for key in (
            "NOT_STORED",
            "CONFIRMED_NONE",
            "READ_COMPLETE",
            "PARTIAL",
            "INACCESSIBLE",
        )})
        states.update(result.clause_state_counts)

        confirmed_none = states["CONFIRMED_NONE"]
        read_complete = states["READ_COMPLETE"]
        partial_clause = states["PARTIAL"]
        unconfirmed = states["NOT_STORED"]
        inaccessible = states["INACCESSIBLE"]
        readable = confirmed_none + read_complete
        complete_ratio = (
            round(read_complete / readable, 4) if readable else None
        )

        by_nation: dict[str, dict[str, int]] = defaultdict(
            lambda: {"transfers": 0, "verified": 0, "completed": 0, "with_clauses": 0}
        )
        for record in records:
            keys = {
                record.buyer_nation_id,
                record.seller_nation_id,
            }
            for nation_id in keys:
                if nation_id is None:
                    continue
                if self.nation_ids and nation_id not in self.nation_ids:
                    continue
                bucket = by_nation[str(nation_id)]
                bucket["transfers"] += 1
                if record.verification == VERIFIED:
                    bucket["verified"] += 1
                if record.transaction_status == STATUS_COMPLETED:
                    bucket["completed"] += 1
                if record.clauses:
                    bucket["with_clauses"] += 1

        skipped_named: Counter[str] = Counter()
        for code, count in result.skipped_by_status.items():
            skipped_named[status_semantics(int(code)).status] += int(count)
        rows_not_walked = max(
            0, result.rows_total - result.parsed_rows - result.empty_slots
        )
        layers = {
            "save_declared_rows": result.rows_total,
            "rows_boundary_parsed": result.parsed_rows,
            "empty_slots": result.empty_slots,
            "rows_not_walked": rows_not_walked,
            "non_transfer_rows": result.non_transfer_rows,
            "unreadable_transfer_rows": result.unreadable_transfer_rows,
            "status_completed": completed,
            "status_pending": pending,
            "status_cancelled": skipped_named.get("CANCELLED", 0),
            "status_rejected": skipped_named.get("REJECTED", 0),
            "status_unrecognized": skipped_named.get("UNKNOWN", 0),
            "records_stored": len(records),
            "duplicate_source_ids": result.duplicate_source_ids,
            "missing_player_uid": result.missing_player_uid,
            "missing_buyer_uid": result.missing_buyer_uid,
            "missing_seller_uid": result.missing_seller_uid,
            "learning_eligible_records": result.learning_eligible_records,
            "note": (
                "声明行数 = 已遍历边界行 + 空槽 + 未遍历尾部；"
                "类型非转会/字段不可读的行不会为了提升覆盖率而强行入库。"
            ),
        }

        return {
            "scope": {
                "nation_ids": list(self.nation_ids) if self.nation_ids else None,
                "clubs_in_records": len(clubs),
                "clubs_with_verified_records": len(verified_clubs),
                "clubs_with_readable_transfer_records": len(verified_clubs),
                "clubs_unreadable": None,
                "league_breakdown": "UNAVAILABLE",
                "league_breakdown_reason": (
                    "当前 FM27 build 的竞赛名称在 fmsave 0.17.0 中不可解析"
                    "（competition_name=None），因此只能按国家/俱乐部统计，"
                    "不得声称已完成联赛级覆盖率。"
                ),
            },
            "transfers": {
                "rows_total": result.rows_total,
                "rows_parsed": result.parsed_rows,
                "rows_stored": len(records),
                "rows_completed": completed,
                "rows_pending": pending,
                "verified": verified,
                "partially_verified": partial,
                "unverified": unverified,
                "by_transfer_type": dict(transfer_types),
                "partial_reasons": dict(partial_reasons.most_common(10)),
                "skipped_by_status": {str(k): v for k, v in result.skipped_by_status.items()},
            },
            "layers": layers,
            "clauses": {
                "transactions_with_clause_records": clause_transactions,
                "clauses_total": sum(clause_types.values()),
                "installments_total": sum(len(r.installments) for r in records),
                "by_type": dict(clause_types),
                "states": dict(states),
            },
            "completeness": {
                "clause_confirmed_none_transactions": confirmed_none,
                "clause_read_complete_transactions": read_complete,
                "clause_partial_transactions": partial_clause,
                "clause_unconfirmed_transactions": unconfirmed,
                "clause_inaccessible_transactions": inaccessible,
                "clause_complete_ratio_of_readable": complete_ratio,
                "note": (
                    "READ_COMPLETE 指条款块存在且全部列表解析成功；"
                    "NOT_STORED 表示存档行内没有条款块，不能推断没有条款。"
                ),
            },
            "by_nation": dict(by_nation),
        }
