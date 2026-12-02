"""证据验证：只允许满足条件的记录进入事实库与学习。

规则（任务书 §10）：

* PARTIALLY_VERIFIED / UNVERIFIED 不得进入真实成交统计与确定性价格模型；
* AI 不能把部分验证交易自动升级为 CONFIRMED；
* 条款数据缺失时保留缺失状态，不推断条款。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .constants import (
    LEARNING_ELIGIBLE_STATUS,
    LEARNING_ELIGIBLE_VERIFICATION,
    PARTIALLY_VERIFIED,
    STATUS_COMPLETED,
    UNVERIFIED,
    VERIFIED,
)
from .extractor import LedgerRecord


@dataclass
class ValidationVerdict:
    verification: str
    learning_eligible: bool
    reasons: list[str] = field(default_factory=list)
    clause_data_complete: bool = False


class TransferEvidenceValidator:
    """对单条记录做最终门禁判断（幂等、无副作用）。"""

    def validate(self, record: LedgerRecord) -> ValidationVerdict:
        reasons = list(record.verification_reasons)
        learning_eligible = (
            record.verification == LEARNING_ELIGIBLE_VERIFICATION
            and record.transaction_status == LEARNING_ELIGIBLE_STATUS
        )
        if not learning_eligible and record.verification == PARTIALLY_VERIFIED:
            reasons.append("部分验证：不进入学习样本")
        if record.verification == UNVERIFIED:
            reasons.append("未验证：不得作为事实")
        clause_complete = record.terms_status in ("READ_COMPLETE", "CONFIRMED_NONE")
        if learning_eligible and not clause_complete:
            reasons.append("条款数据不完整：学习时保留缺失状态")
        return ValidationVerdict(
            verification=record.verification
            if record.verification in (VERIFIED, PARTIALLY_VERIFIED, UNVERIFIED)
            else UNVERIFIED,
            learning_eligible=learning_eligible,
            reasons=reasons,
            clause_data_complete=clause_complete,
        )

    def partition(self, records: list[LedgerRecord]) -> dict[str, list[LedgerRecord]]:
        buckets: dict[str, list[LedgerRecord]] = {
            VERIFIED: [],
            PARTIALLY_VERIFIED: [],
            UNVERIFIED: [],
        }
        for record in records:
            verdict = self.validate(record)
            buckets[verdict.verification].append(record)
        return buckets

    @staticmethod
    def completed_verified(records: list[LedgerRecord]) -> list[LedgerRecord]:
        return [
            record
            for record in records
            if record.verification == VERIFIED
            and record.transaction_status == STATUS_COMPLETED
        ]
