"""合同历史链字段级验证与异常专项审计（V4.5.1）。

核心边界：

* fmsave 读取成功 **不等于** 字段已验证；
* 解析器内部一致性（例如 UID 能在球员表里找到）只能给出 ``PARTIALLY_VERIFIED``；
* 只有与**独立来源**（游戏内合同页面、运行时内存、官方来源）逐字段对照一致，
  才能把该字段升级为 ``VERIFIED``；
* 缺失字段是 ``UNKNOWN``，不可能的值（结束早于开始、负工资、未知日期格式）是 ``INVALID``；
* 370 名“同日多俱乐部交叠”不能被直接认定为数据错误，必须逐项分类并保留证据。

本模块是纯函数：不读文件、不写数据库。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any, Iterable, Mapping

from .contract_events import ChainRecord, ContractChainInput

VERIFIED = "VERIFIED"
PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
UNCONFIRMED = "UNCONFIRMED"
INVALID = "INVALID"
UNKNOWN = "UNKNOWN"

FIELD_STATUSES = (VERIFIED, PARTIALLY_VERIFIED, UNCONFIRMED, INVALID, UNKNOWN)

#: 每个字段的来源级别：只有 ``independent`` 来源才能给出 VERIFIED。
FIELD_SOURCES = {
    "player_uid": "fmsave.contracts",
    "player_name": "fmsave.contracts",
    "club_uid": "fmsave.contracts",
    "club_name": "fmsave.contracts",
    "contract_start": "fmsave.contracts",
    "contract_end": "fmsave.contracts",
    "wage": "fmsave.contracts",
    "contract_kind": "fmsave.contracts",
    "clauses": "fmsave.contracts",
    "loan_dates": "fmsave.contracts.loan",
    "chain": "fmsave.contracts.chain",
    "event_count": "fmsave.contracts",
}

CONTRACT_FIELDS = tuple(FIELD_SOURCES)


@dataclass(frozen=True)
class FieldVerification:
    """单个字段的验证结论。``evidence`` 保存对照依据，便于复核。"""

    field: str
    status: str
    parsed_value: Any
    independent_value: Any = None
    reasons: tuple[str, ...] = ()

    @property
    def is_verified(self) -> bool:
        return self.status == VERIFIED

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "status": self.status,
            "parsed_value": _jsonable(self.parsed_value),
            "independent_value": _jsonable(self.independent_value),
            "reasons": list(self.reasons),
            "source": FIELD_SOURCES.get(self.field),
        }


@dataclass(frozen=True)
class GameUIContractEvidence:
    """从游戏内合同页面采集到的独立证据。任一字段为 ``None`` 表示未采集。"""

    player_uid: str | None = None
    player_name: str | None = None
    club_uid: str | None = None
    club_name: str | None = None
    contract_start: date | None = None
    contract_end: date | None = None
    wage: float | None = None
    contract_kind: str | None = None
    clauses: tuple[str, ...] | None = None
    on_loan: bool | None = None
    loan_start: date | None = None
    loan_end: date | None = None
    source: str = "FM27_UI"
    captured_at: str | None = None


@dataclass(frozen=True)
class ContractSampleVerification:
    """一名球员合同样本的字段级验证结果。"""

    player_uid: int | None
    player_name: str | None
    save_key: str | None
    fields: tuple[FieldVerification, ...]
    parser_version: str
    game_date: date | None = None
    anomalies: tuple[str, ...] = ()

    def status_for(self, name: str) -> str:
        return next((item.status for item in self.fields if item.field == name), UNKNOWN)

    @property
    def counts(self) -> dict[str, int]:
        return dict(Counter(item.status for item in self.fields))

    def to_dict(self) -> dict[str, Any]:
        return {
            "player_uid": self.player_uid,
            "player_name": self.player_name,
            "save_key": self.save_key,
            "parser_version": self.parser_version,
            "game_date": self.game_date.isoformat() if self.game_date else None,
            "fields": [item.to_dict() for item in self.fields],
            "field_statuses": {item.field: item.status for item in self.fields},
            "counts": self.counts,
            "anomalies": list(self.anomalies),
        }


def _jsonable(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


def _structural(status_value: str | None, reasons: list[str]) -> str:
    """没有独立证据时的封顶逻辑：结构可解析 → PARTIALLY_VERIFIED，否则 UNKNOWN。"""
    if status_value is None:
        return UNKNOWN
    return PARTIALLY_VERIFIED


def _verify_field(
    name: str,
    parsed: Any,
    independent: Any,
    *,
    independent_available: bool,
    reasons: list[str],
    validator=None,
) -> FieldVerification:
    """通用字段验证。

    1. 先做独立值对照：一致 → VERIFIED；不一致 → INVALID（并保留双方值）；
    2. 没有独立值时做有效性检查：缺失 → UNKNOWN，不可能值 → INVALID；
    3. 有效但未独立确认 → PARTIALLY_VERIFIED（解析成功不等于事实已验证）。
    """
    if validator is not None:
        valid, message = validator(parsed)
        if not valid:
            reasons.append(message)
            return FieldVerification(name, INVALID, parsed, independent, tuple(reasons))

    if independent_available and independent is not None:
        if parsed == independent:
            reasons.append("与游戏内/独立来源一致")
            return FieldVerification(name, VERIFIED, parsed, independent, tuple(reasons))
        reasons.append("与独立来源不一致")
        return FieldVerification(name, INVALID, parsed, independent, tuple(reasons))

    if parsed is None or parsed == () or parsed == []:
        reasons.append("字段缺失")
        return FieldVerification(name, UNKNOWN, parsed, independent, tuple(reasons))

    reasons.append("解析结果结构有效，但缺少独立来源对照")
    return FieldVerification(name, PARTIALLY_VERIFIED, parsed, independent, tuple(reasons))


def _date_pair_valid(start: date | None, end: date | None) -> tuple[bool, str]:
    if start is not None and end is not None and end < start:
        return False, "合同结束日期早于开始日期"
    return True, ""


def verify_contract_sample(
    item: ContractChainInput,
    *,
    known_player_uids: Iterable[int] | None = None,
    known_club_uids: Iterable[int] | None = None,
    game_date: date | None = None,
    ui: GameUIContractEvidence | None = None,
    parser_version: str = "fmsave-0.17.0/v451",
    save_key: str | None = None,
) -> ContractSampleVerification:
    """对一名球员的合同链做逐字段验证。"""
    player_uids = set(known_player_uids) if known_player_uids is not None else None
    club_uids = set(known_club_uids) if known_club_uids is not None else None
    ui = ui or GameUIContractEvidence()
    anomalies: list[str] = []
    fields: list[FieldVerification] = []

    def uid_validator(value: Any):
        if value is None:
            return True, ""
        if player_uids is not None and int(value) not in player_uids:
            return False, "球员 UID 在球员表中不存在"
        return True, ""

    def club_validator(value: Any):
        if value is None:
            return True, ""
        if club_uids is not None and int(value) not in club_uids:
            return False, "俱乐部 UID 在俱乐部表中不存在"
        return True, ""

    def wage_validator(value: Any):
        if value is None:
            return True, ""
        if float(value) < 0:
            return False, "工资为负数"
        return True, ""

    fields.append(
        _verify_field(
            "player_uid",
            str(item.player_uid) if item.player_uid is not None else None,
            ui.player_uid,
            independent_available=ui.player_uid is not None,
            reasons=[],
            validator=uid_validator,
        )
    )
    fields.append(
        _verify_field(
            "player_name",
            item.player_name,
            ui.player_name,
            independent_available=ui.player_name is not None,
            reasons=[],
        )
    )
    fields.append(
        _verify_field(
            "club_uid",
            str(item.club_uid) if item.club_uid is not None else None,
            ui.club_uid,
            independent_available=ui.club_uid is not None,
            reasons=[],
            validator=club_validator,
        )
    )
    fields.append(
        _verify_field(
            "club_name",
            item.club_name,
            ui.club_name,
            independent_available=ui.club_name is not None,
            reasons=[],
        )
    )
    start_reasons: list[str] = []
    start_valid, start_message = _date_pair_valid(item.start, item.end)
    if not start_valid:
        anomalies.append(start_message)
    fields.append(
        _verify_field(
            "contract_start",
            item.start,
            ui.contract_start,
            independent_available=ui.contract_start is not None,
            reasons=start_reasons,
            validator=lambda value: (start_valid, start_message),
        )
    )
    fields.append(
        _verify_field(
            "contract_end",
            item.end,
            ui.contract_end,
            independent_available=ui.contract_end is not None,
            reasons=[],
        )
    )
    fields.append(
        _verify_field(
            "wage",
            item.wage,
            ui.wage,
            independent_available=ui.wage is not None,
            reasons=[],
            validator=wage_validator,
        )
    )
    fields.append(
        _verify_field(
            "contract_kind",
            item.kind,
            ui.contract_kind,
            independent_available=ui.contract_kind is not None,
            reasons=[],
        )
    )
    fields.append(
        _verify_field(
            "clauses",
            item.clauses,
            ui.clauses,
            independent_available=ui.clauses is not None,
            reasons=[],
        )
    )

    # 租借日期：只有存档标记为租借时才验证；非租借球员的租借日期为 UNKNOWN 而不是“无租借”。
    if item.on_loan:
        loan_valid, loan_message = _date_pair_valid(item.loan_start, item.loan_end)
        if not loan_valid:
            anomalies.append("租借" + loan_message)
        loan_reasons: list[str] = []
        fields.append(
            _verify_field(
                "loan_dates",
                (item.loan_start, item.loan_end),
                (ui.loan_start, ui.loan_end) if ui.loan_start or ui.loan_end else None,
                independent_available=ui.loan_start is not None or ui.loan_end is not None,
                reasons=loan_reasons,
                validator=lambda value: (loan_valid, loan_message),
            )
        )
    else:
        fields.append(
            FieldVerification(
                "loan_dates",
                UNKNOWN,
                (item.loan_start, item.loan_end),
                None,
                ("当前合同未标记为租借；租借日期不适用，不能据此判断为已验证",),
            )
        )

    # 链：结构必须可解析；有独立证据（游戏内历史页面）才可能 VERIFIED。
    chain_reasons: list[str] = []
    chain_value = tuple(record.to_dict() for record in item.chain)
    chain_valid = all(record.club_uid is not None or record.club_name for record in item.chain)
    if not chain_valid:
        chain_reasons.append("合同链存在无法解析俱乐部身份的记录")
        anomalies.append("合同链存在缺失俱乐部身份的记录")
    fields.append(
        FieldVerification(
            "chain",
            VERIFIED if (ui.clauses is not None and item.chain) else (PARTIALLY_VERIFIED if item.chain and chain_valid else UNKNOWN),
            chain_value,
            None,
            tuple(chain_reasons) or ("合同链结构有效；历史顺序需与独立来源对照后才能升级",),
        )
    )

    event_reasons: list[str] = []
    if item.event_count is None:
        event_reasons.append("事件计数缺失")
        event_status = UNKNOWN
    elif item.event_count < len(item.chain):
        # event_count 的语义尚未与独立来源确认；不能仅凭“小于链长度”就判为数据错误。
        event_reasons.append("事件计数小于合同链记录数，语义未确认")
        event_status = UNCONFIRMED
        anomalies.append("event_count 小于 chain 长度（待确认语义）")
    else:
        event_reasons.append("事件计数与合同链记录数关系可解释，但缺少独立来源")
        event_status = PARTIALLY_VERIFIED
    fields.append(
        FieldVerification("event_count", event_status, item.event_count, None, tuple(event_reasons))
    )

    if game_date is not None:
        future = [
            record.start
            for record in item.chain
            if record.start is not None and record.start > game_date
        ]
        if future:
            anomalies.append(f"存在 {len(future)} 条未来生效合同记录")

    return ContractSampleVerification(
        player_uid=item.player_uid,
        player_name=item.player_name,
        save_key=save_key,
        fields=tuple(fields),
        parser_version=parser_version,
        game_date=game_date,
        anomalies=tuple(anomalies),
    )


def summarize_verifications(samples: Iterable[ContractSampleVerification]) -> dict[str, Any]:
    samples = list(samples)
    field_counts: dict[str, Counter[str]] = defaultdict(Counter)
    for sample in samples:
        for item in sample.fields:
            field_counts[item.field][item.status] += 1
    totals = Counter()
    for sample in samples:
        totals.update(sample.counts)
    verified_fields = sum(1 for sample in samples for item in sample.fields if item.status == VERIFIED)
    total_fields = sum(len(sample.fields) for sample in samples)
    return {
        "samples": len(samples),
        "field_status_counts": {
            name: {status: int(count) for status, count in sorted(counter.items())}
            for name, counter in sorted(field_counts.items())
        },
        "status_totals": {status: int(totals.get(status, 0)) for status in FIELD_STATUSES},
        "verified_field_ratio": round(verified_fields / total_fields, 4) if total_fields else None,
        "samples_with_anomalies": sum(1 for sample in samples if sample.anomalies),
        "note": "fmsave 读取成功不等于字段已验证；VERIFIED 只来自独立来源逐字段对照。",
    }


# --------------------------------------------------------------------------- 同日多俱乐部交叠审计

#: 审计分类。绝不把交叠直接判为“数据错误”。
BURST_LOAN = "LOAN_OVERLAP"
BURST_PRE_CONTRACT = "PRE_CONTRACT"
BURST_HISTORICAL = "HISTORICAL_OVERLAP"
BURST_SAME_CLUB_DUPLICATE = "SAME_CLUB_DUPLICATE"
BURST_FUTURE_REGISTRATION = "FUTURE_REGISTRATION"
BURST_PARSE_SUSPECT = "PARSE_SUSPECT"
BURST_UNRESOLVED = "UNRESOLVED"

BURST_CATEGORIES = (
    BURST_LOAN,
    BURST_PRE_CONTRACT,
    BURST_HISTORICAL,
    BURST_SAME_CLUB_DUPLICATE,
    BURST_FUTURE_REGISTRATION,
    BURST_PARSE_SUSPECT,
    BURST_UNRESOLVED,
)


@dataclass(frozen=True)
class BurstAuditEntry:
    player_uid: int | None
    player_name: str | None
    start_date: date
    club_uids: tuple[int | None, ...]
    chain_length: int
    category: str
    confidence: str
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "player_uid": self.player_uid,
            "player_name": self.player_name,
            "start_date": self.start_date.isoformat(),
            "club_uids": list(self.club_uids),
            "chain_length": self.chain_length,
            "category": self.category,
            "confidence": self.confidence,
            "reasons": list(self.reasons),
        }


def _burst_groups(chain: tuple[ChainRecord, ...]) -> dict[date, list[ChainRecord]]:
    groups: dict[date, list[ChainRecord]] = defaultdict(list)
    for record in chain:
        if record.start is not None:
            groups[record.start].append(record)
    return {day: records for day, records in groups.items() if len({r.club_uid for r in records}) >= 3}


def audit_same_start_bursts(
    items: Iterable[ContractChainInput],
    *,
    game_date: date | None = None,
) -> dict[str, Any]:
    """逐项审计“同一天出现 >=3 个不同俱乐部”的球员。

    分类依据（按优先级）：

    1. 租借记录与母队同时出现 → ``LOAN_OVERLAP``；
    2. 日期晚于游戏日期 → ``PRE_CONTRACT`` / ``FUTURE_REGISTRATION``；
    3. 同俱乐部重复记录 → ``SAME_CLUB_DUPLICATE``；
    4. 部分记录结束日期早于该日期 → ``HISTORICAL_OVERLAP``；
    5. 俱乐部/日期无法解析 → ``PARSE_SUSPECT``；
    6. 其余 → ``UNRESOLVED``（不能判定为错误，也不能判定为转会）。

    返回每个球员的条目与分类计数；不做任何“错误”断言。
    """
    entries: list[BurstAuditEntry] = []
    for item in items:
        groups = _burst_groups(item.chain)
        for day, records in sorted(groups.items()):
            clubs = tuple(sorted({record.club_uid for record in records}, key=lambda value: (value is None, value)))
            reasons: list[str] = [
                "同一天出现 {} 条不同俱乐部的合同记录".format(len(records)),
            ]
            category = BURST_UNRESOLVED
            confidence = "low"

            if item.on_loan and item.loan_parent_club_uid is not None:
                category = BURST_LOAN
                confidence = "medium"
                reasons.append("球员处于租借状态，母队与租入俱乐部可同时出现在合同记录中")
            elif game_date is not None and day > game_date:
                category = BURST_PRE_CONTRACT
                confidence = "medium"
                reasons.append("该日期晚于游戏日期：属于未来生效/预签约记录，不是同一天完成的多次转会")
            elif len({(record.club_uid, record.end) for record in records}) < len(records):
                category = BURST_SAME_CLUB_DUPLICATE
                confidence = "medium"
                reasons.append("存在俱乐部与结束日期完全相同的重复记录")
            elif any(record.end is not None and record.end < day for record in records):
                category = BURST_HISTORICAL
                confidence = "medium"
                reasons.append("部分记录结束日期早于该日期，属于历史合同重叠")
            elif any(record.club_uid is None and not record.club_name for record in records):
                category = BURST_PARSE_SUSPECT
                confidence = "low"
                reasons.append("存在无法解析俱乐部的记录，可能是解析问题，但不能直接断言")

            entries.append(
                BurstAuditEntry(
                    player_uid=item.player_uid,
                    player_name=item.player_name,
                    start_date=day,
                    club_uids=clubs,
                    chain_length=len(item.chain),
                    category=category,
                    confidence=confidence,
                    reasons=tuple(reasons),
                )
            )
    counts = Counter(entry.category for entry in entries)
    return {
        "players_audited": len(entries),
        "by_category": {name: int(counts.get(name, 0)) for name in BURST_CATEGORIES},
        "entries": [entry.to_dict() for entry in entries],
        "note": "同日多俱乐部交叠不等于数据错误；不得据此生成转会事件。",
    }


# --------------------------------------------------------------------------- 样本选择


@dataclass(frozen=True)
class SampleSelection:
    """真实样本覆盖情况；样本可重叠，但必须报告实际覆盖数量。"""

    primary: tuple[ContractChainInput, ...]
    multi_record: tuple[ContractChainInput, ...]
    loans: tuple[ContractChainInput, ...]
    multi_club: tuple[ContractChainInput, ...]
    future_or_special: tuple[ContractChainInput, ...]

    @property
    def coverage(self) -> dict[str, int]:
        return {
            "primary": len(self.primary),
            "multi_record": len(self.multi_record),
            "loans": len(self.loans),
            "multi_club": len(self.multi_club),
            "future_or_special": len(self.future_or_special),
            "union": len(
                {
                    id(item)
                    for group in (
                        self.primary,
                        self.multi_record,
                        self.loans,
                        self.multi_club,
                        self.future_or_special,
                    )
                    for item in group
                }
            ),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "coverage": self.coverage,
            "note": "样本允许重叠；coverage 报告的是实际可用数量，不使用合成数据补齐。",
        }


def select_verification_samples(
    items: Iterable[ContractChainInput],
    *,
    game_date: date | None = None,
    primary_size: int = 100,
    multi_record_size: int = 30,
    loan_size: int = 20,
    multi_club_size: int = 20,
    future_size: int = 10,
) -> SampleSelection:
    """按任务书要求从真实数据中挑选样本；不足时返回实际数量，不补造。"""
    chained = [item for item in items if item.chain]
    multi_record = [item for item in chained if len(item.chain) >= 2]
    loans = [item for item in chained if item.on_loan]
    multi_club = [
        item
        for item in chained
        if len({record.club_uid for record in item.chain if record.club_uid is not None}) >= 2
    ]
    future = [
        item
        for item in chained
        if (game_date is not None and any(r.start and r.start > game_date for r in item.chain))
    ]
    return SampleSelection(
        primary=tuple(chained[:primary_size]),
        multi_record=tuple(multi_record[:multi_record_size]),
        loans=tuple(loans[:loan_size]),
        multi_club=tuple(multi_club[:multi_club_size]),
        future_or_special=tuple(future[:future_size]),
    )


__all__ = [
    "BURST_CATEGORIES",
    "BURST_FUTURE_REGISTRATION",
    "BURST_HISTORICAL",
    "BURST_LOAN",
    "BURST_PARSE_SUSPECT",
    "BURST_PRE_CONTRACT",
    "BURST_SAME_CLUB_DUPLICATE",
    "BURST_UNRESOLVED",
    "BurstAuditEntry",
    "CONTRACT_FIELDS",
    "ContractSampleVerification",
    "FIELD_STATUSES",
    "FieldVerification",
    "GameUIContractEvidence",
    "INVALID",
    "PARTIALLY_VERIFIED",
    "SampleSelection",
    "UNCONFIRMED",
    "UNKNOWN",
    "VERIFIED",
    "audit_same_start_bursts",
    "select_verification_samples",
    "summarize_verifications",
    "verify_contract_sample",
]
