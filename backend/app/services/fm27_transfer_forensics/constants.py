"""FM27 存档转会分区的稳定常量与语义登记（V4.5.3-R1）。

所有偏移/标签都来自对真实存档的实测，并在
``docs/v4.5.3/SAVE_TRANSFER_SCHEMA_REPORT.md`` 中记录证据。
"""

from __future__ import annotations

from dataclasses import dataclass

TRANSFER_SECTION = "transfer_man"

#: 实测可用（并能完整遍历 21,608 行）的 transfer_man schema。
SUPPORTED_SECTION_SCHEMAS: frozenset[int] = frozenset({35, 36})

SECTION_TAG = b"\x03\x01tad."
ROW_TAG = b"\x14\x00"
PRIMARY_COUNT_AT = 9
PRIMARY_START = 13

#: 行类型（行首字节）。只有 2/3 有可验证的转让语义。
KIND_PERMANENT = 2
KIND_LOAN = 3
KIND_OTHER = 4
KIND_INTERNAL_LIST = 9
KIND_UNCLASSIFIED = 10

LEDGER_ELIGIBLE_KINDS: frozenset[int] = frozenset({KIND_PERMANENT, KIND_LOAN})

KIND_LABELS: dict[int, str] = {
    KIND_PERMANENT: "PERMANENT",
    KIND_LOAN: "LOAN",
    KIND_OTHER: "OTHER",
    KIND_INTERNAL_LIST: "INTERNAL_LIST",
    KIND_UNCLASSIFIED: "UNCLASSIFIED",
}

#: 状态码语义。``verification`` 表示该映射的证据等级：
#:
#: * VERIFIED：真实数据统计 + 样本一致（当前仅 20）；
#: * PARTIALLY_VERIFIED：有统计支持，但缺少游戏内逐笔对照；
#: * UNVERIFIED：只有结构猜测，不得当作事实。
@dataclass(frozen=True, slots=True)
class StatusSemantics:
    status: str
    verification: str
    evidence: str


STATUS_SEMANTICS: dict[int, StatusSemantics] = {
    20: StatusSemantics(
        "COMPLETED",
        "VERIFIED",
        "10,918 条永久转会中 90.1% 球员当前俱乐部=买方且 100% 交易日期早于游戏日期；"
        "租借 788 条中 96.9% 一致。见 FORENSIC_DATA_SOURCE_REPORT.md。",
    ),
    19: StatusSemantics(
        "PENDING",
        "PARTIALLY_VERIFIED",
        "73 条中 70 条交易日期晚于游戏日期（多为自由身预签约），未见已完成样本。",
    ),
    15: StatusSemantics(
        "CANCELLED",
        "PARTIALLY_VERIFIED",
        "5,029 条永久转会全部早于游戏日期，但 0 条球员仍在买方俱乐部；与“失败/取消报价”一致。",
    ),
    16: StatusSemantics(
        "REJECTED",
        "PARTIALLY_VERIFIED",
        "14 条永久转会全部早于游戏日期且 0 条球员在买方；样本过少，语义仅作候选。",
    ),
    # 活跃报价：fmsave TransferOfferStatus.SUBMITTED=0 / CONTRACT=5。当前仍未完成，
    # 只进入原始观测账本，绝不进入已完成交易统计与金额学习。
    0: StatusSemantics(
        "NEGOTIATING",
        "PARTIALLY_VERIFIED",
        "fmsave 0.17.0 TransferOfferStatus.SUBMITTED=0；报价已提交、等待回应。",
    ),
    5: StatusSemantics(
        "AGREED",
        "PARTIALLY_VERIFIED",
        "fmsave 0.17.0 TransferOfferStatus.CONTRACT=5；已进入合同阶段，尚未完成。",
    ),
}

UNKNOWN_STATUS = StatusSemantics("UNKNOWN", "UNVERIFIED", "状态码未验证，仅保存原始值，不参与统计。")

#: 条款读取状态。没有条款记录 **不等于** 没有条款。
TERMS_NOT_STORED = "NOT_STORED"  # 行内无条款块：无法确认是否存在条款
TERMS_CONFIRMED_NONE = "CONFIRMED_NONE"  # 条款块存在且解析成功、内容为空
TERMS_READ_COMPLETE = "READ_COMPLETE"  # 条款块存在且全部列表解析成功
TERMS_PARTIAL = "PARTIAL"  # 条款块存在但部分解析失败
TERMS_INACCESSIBLE = "INACCESSIBLE"  # 结构不支持/版本闸门拒绝

#: 条款类型（写入 transfer_clauses.clause_type）。
CLAUSE_INSTALLMENT = "INSTALLMENT"
CLAUSE_APPEARANCE = "APPEARANCE_FEE"
CLAUSE_INTERNATIONAL_APPEARANCE = "INTERNATIONAL_APPEARANCE_FEE"
CLAUSE_SELL_ON_PROFIT = "SELL_ON_PROFIT_PERCENT"
#: 条款块中第 4/5 个 6 字节列表：结构可读（tag+金额+阈值），语义未校准。
CLAUSE_EXTRA_BONUS = "EXTRA_BONUS"
#: 租借行 schema 36 的出场/未出场月费；语义来自 fmsave 文档，未在游戏界面复核。
CLAUSE_LOAN_MONTHLY_FEE = "LOAN_MONTHLY_FEE"

#: 基础货币未知：存档未声明币种，禁止猜测。
UNKNOWN_CURRENCY = "UNKNOWN"


def status_semantics(code: int) -> StatusSemantics:
    return STATUS_SEMANTICS.get(code, UNKNOWN_STATUS)


def kind_label(kind: int) -> str:
    return KIND_LABELS.get(kind, f"KIND_{kind}")
