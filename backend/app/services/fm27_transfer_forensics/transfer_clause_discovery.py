"""把真实条款块转换成可入库的条款记录（只读、确定性）。

只使用 ``RawTerms`` 中已经解析成功的字段；不使用金额反推条款。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .constants import (
    CLAUSE_APPEARANCE,
    CLAUSE_EXTRA_BONUS,
    CLAUSE_INSTALLMENT,
    CLAUSE_INTERNATIONAL_APPEARANCE,
    CLAUSE_LOAN_MONTHLY_FEE,
    CLAUSE_SELL_ON_PROFIT,
    KIND_LOAN,
    TERMS_READ_COMPLETE,
)
from .transfer_record_discovery import RawTerms, RawTransferRow


@dataclass(frozen=True, slots=True)
class DiscoveredClause:
    clause_type: str
    amount: float | None = None
    percentage: float | None = None
    trigger_condition: str | None = None
    mandatory: bool = False
    conditional: bool = True
    raw_value: str | None = None
    verification_status: str = "VERIFIED"
    dedupe_key: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "clause_type": self.clause_type,
            "amount": self.amount,
            "percentage": self.percentage,
            "trigger_condition": self.trigger_condition,
            "mandatory": self.mandatory,
            "conditional": self.conditional,
            "raw_value": self.raw_value,
            "verification_status": self.verification_status,
            "dedupe_key": self.dedupe_key,
        }


def _key(source_record_id: str, clause_type: str, index: int) -> str:
    basis = f"{source_record_id}|{clause_type}|{index}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:40]


def discover_clauses(row: RawTransferRow, source_record_id: str) -> list[DiscoveredClause]:
    """从一行真实记录提取条款。没有条款块时返回空列表（不代表没有条款）。

    租借行（kind=3）与永久转会行使用同一套条款块结构，但金额语义不同：
    租借的 ``installments`` 是租借费分期，``appearance`` 是租借期间出场奖励。
    """

    terms: RawTerms = row.terms
    if not terms.present or terms.status != TERMS_READ_COMPLETE:
        return []
    is_loan = row.kind == KIND_LOAN
    fee_label = "租借费" if is_loan else "转会费"
    appearance_label = "租借期间联赛出场" if is_loan else "联赛出场"
    international_label = "租借期间国家队出场" if is_loan else "国家队出场"
    clauses: list[DiscoveredClause] = []
    for index, (total, count, interval) in enumerate(terms.installments):
        clauses.append(
            DiscoveredClause(
                clause_type=CLAUSE_INSTALLMENT,
                amount=float(total),
                trigger_condition=f"{fee_label}分 {count} 期，每 {interval} 个月一期（总额语义未验证）",
                mandatory=True,
                conditional=False,
                raw_value=(
                    f"total={total};count={count};interval_months={interval};"
                    f"basis=UNVERIFIED_TOTAL;row_kind={'loan' if is_loan else 'permanent'}"
                ),
                verification_status="PARTIALLY_VERIFIED",
                dedupe_key=_key(source_record_id, CLAUSE_INSTALLMENT, index),
            )
        )
    for index, (fee, appearances) in enumerate(terms.appearance_fees):
        clauses.append(
            DiscoveredClause(
                clause_type=CLAUSE_APPEARANCE,
                amount=float(fee),
                trigger_condition=f"{appearance_label}达到 {appearances} 次",
                raw_value=f"fee={fee};appearances={appearances}",
                dedupe_key=_key(source_record_id, CLAUSE_APPEARANCE, index),
            )
        )
    for index, (fee, appearances) in enumerate(terms.international_appearance_fees):
        clauses.append(
            DiscoveredClause(
                clause_type=CLAUSE_INTERNATIONAL_APPEARANCE,
                amount=float(fee),
                trigger_condition=f"{international_label}达到 {appearances} 次",
                raw_value=f"fee={fee};appearances={appearances}",
                dedupe_key=_key(
                    source_record_id, CLAUSE_INTERNATIONAL_APPEARANCE, index
                ),
            )
        )
    if terms.sell_on_profit_percent:
        clauses.append(
            DiscoveredClause(
                clause_type=CLAUSE_SELL_ON_PROFIT,
                percentage=float(terms.sell_on_profit_percent),
                trigger_condition="二次转售利润分成",
                conditional=True,
                raw_value=f"profit_percent={terms.sell_on_profit_percent}",
                dedupe_key=_key(source_record_id, CLAUSE_SELL_ON_PROFIT, 0),
            )
        )
    # list4/list5：结构与出场费一致，但 fmsave 未公开语义。保存真实原值，
    # 以 UNVERIFIED 进入数据库，绝不当作已确认的进球/奖杯奖金。
    for index, item in enumerate(terms.extra_bonuses):
        clauses.append(
            DiscoveredClause(
                clause_type=CLAUSE_EXTRA_BONUS,
                amount=float(item.fee),
                trigger_condition=(
                    f"附加奖励阈值 {item.threshold}（{item.list_key}，语义未校准）"
                ),
                conditional=True,
                verification_status="UNVERIFIED",
                raw_value=(
                    f"list={item.list_key};fee={item.fee};threshold={item.threshold};"
                    f"raw={item.raw_hex}"
                ),
                dedupe_key=_key(source_record_id, CLAUSE_EXTRA_BONUS, index),
            )
        )
    # 租借 schema 36 月费：语义来自 fmsave loan_offers() 文档，未在游戏界面复核。
    monthly_items = (
        ("playing_monthly_fee", terms.monthly_fee_playing),
        ("unused_monthly_fee", terms.monthly_fee_unused),
    )
    for index, (field, value) in enumerate(monthly_items):
        if not value:
            continue
        clauses.append(
            DiscoveredClause(
                clause_type=CLAUSE_LOAN_MONTHLY_FEE,
                amount=float(value),
                trigger_condition=(
                    "租借期间每月"
                    + ("出场费" if field == "playing_monthly_fee" else "未出场费")
                    + "（schema 36 字段，未在游戏界面复核）"
                ),
                mandatory=True,
                conditional=False,
                verification_status="PARTIALLY_VERIFIED",
                raw_value=f"field={field};value={value}",
                dedupe_key=_key(source_record_id, CLAUSE_LOAN_MONTHLY_FEE, index),
            )
        )
    return clauses


def expand_installments(
    clause: DiscoveredClause, *, transfer_date: object, source_record_id: str
) -> list[dict[str, object]]:
    """把“金额/期数/间隔”展开成逐期记录（只展开期数，不编造金额）。

    真实样本中条款金额可能大于基础转会费，说明“总额 vs 每期金额”语义未验证，
    因此逐期 ``amount`` 一律保持 NULL，``schedule_basis=UNVERIFIED_SEMANTICS``；
    到期日同样保持 NULL。
    """

    if clause.clause_type != CLAUSE_INSTALLMENT or not clause.raw_value:
        return []
    parsed: dict[str, str] = {}
    for part in clause.raw_value.split(";"):
        if "=" in part:
            key, value = part.split("=", 1)
            parsed[key] = value
    try:
        total = int(parsed.get("total", "0"))
        count = int(parsed.get("count", "0"))
        interval = int(parsed.get("interval_months", "0"))
    except ValueError:
        return []
    if total <= 0 or count <= 0:
        return []
    # 真实样本存在“条款金额 > 基础转会费”的情况（如 20,000,000 基础费 + 30,000,000 分期），
    # 说明“总额 vs 每期金额”语义尚未验证。禁止用除法编造每期金额，逐期金额保持 NULL。
    rows: list[dict[str, object]] = []
    for index in range(1, count + 1):
        rows.append(
            {
                "installment_index": index,
                "installment_count": count,
                "interval_months": interval,
                "amount": None,
                "due_date": None,
                "status": "UNKNOWN",
                "schedule_basis": "UNVERIFIED_SEMANTICS",
                "source_record_id": source_record_id,
                "dedupe_key": hashlib.sha256(
                    f"{source_record_id}|INSTALLMENT|{index}".encode("utf-8")
                ).hexdigest()[:40],
            }
        )
    return rows
