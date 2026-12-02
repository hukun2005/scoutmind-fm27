"""合同历史链 → 可审计事件（V4.5.0）。

**最重要的边界：合同链不是转会账本。**

fmsave 的 ``Contract.chain`` 只说明“该球员在某个俱乐部有一条注册/合同记录”，
它不提供转会费、成交日期、交易方式或官宣时间。因此本模块：

* 只从合同链派生合同/租借/俱乐部变化事件，绝不生成 ``TRANSFER_COMPLETED``；
* 不把合同开始日期当作转会成交日期；
* 不把工资当作转会费；
* 无法证明的金额、日期、交易类型一律保持 ``None``；
* 每条事件都保留来源、推导规则与验证状态，供后续与游戏界面或内存数据交叉验证。

验证状态含义：

* ``VERIFIED``：已与独立来源（游戏界面/内存）交叉核对——本模块不会自行给出；
* ``PARTIALLY_VERIFIED``：球员与俱乐部身份可解析、日期结构有效，但字段仍来自
  fmsave 标注为 “unconfirmed” 的读取结果；
* ``NOT_VERIFIED``：字段缺失、身份未解析或存在歧义；
* 不存在的字段用 ``None`` 表示，绝不用 0 或猜测值填充。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any, Iterable, Mapping


class ContractEventType(str, Enum):
    """事件分类（与任务书一致）。"""

    CONTRACT_STARTED = "CONTRACT_STARTED"
    CONTRACT_RENEWED = "CONTRACT_RENEWED"
    CONTRACT_EXTENDED = "CONTRACT_EXTENDED"
    CONTRACT_TERMINATED = "CONTRACT_TERMINATED"
    LOAN_STARTED = "LOAN_STARTED"
    LOAN_ENDED = "LOAN_ENDED"
    LOAN_EXTENDED = "LOAN_EXTENDED"
    TRANSFER_AGREED = "TRANSFER_AGREED"
    TRANSFER_COMPLETED = "TRANSFER_COMPLETED"
    PRE_CONTRACT_SIGNED = "PRE_CONTRACT_SIGNED"
    CLUB_CHANGED = "CLUB_CHANGED"
    UNKNOWN_EVENT = "UNKNOWN_EVENT"


#: 只有这些事件可以由合同链直接派生；转会类事件必须来自其他来源。
CHAIN_DERIVABLE_EVENTS = frozenset(
    {
        ContractEventType.CONTRACT_STARTED,
        ContractEventType.CONTRACT_RENEWED,
        ContractEventType.CONTRACT_EXTENDED,
        ContractEventType.CONTRACT_TERMINATED,
        ContractEventType.LOAN_STARTED,
        ContractEventType.LOAN_ENDED,
        ContractEventType.LOAN_EXTENDED,
        ContractEventType.PRE_CONTRACT_SIGNED,
        ContractEventType.CLUB_CHANGED,
        ContractEventType.UNKNOWN_EVENT,
    }
)

EVENT_CATEGORY = {
    ContractEventType.CONTRACT_STARTED: "contract",
    ContractEventType.CONTRACT_RENEWED: "contract",
    ContractEventType.CONTRACT_EXTENDED: "contract",
    ContractEventType.CONTRACT_TERMINATED: "contract",
    ContractEventType.LOAN_STARTED: "loan",
    ContractEventType.LOAN_ENDED: "loan",
    ContractEventType.LOAN_EXTENDED: "loan",
    ContractEventType.TRANSFER_AGREED: "transfer",
    ContractEventType.TRANSFER_COMPLETED: "transfer",
    ContractEventType.PRE_CONTRACT_SIGNED: "pre_contract",
    ContractEventType.CLUB_CHANGED: "club_change",
    ContractEventType.UNKNOWN_EVENT: "unknown",
}

VERIFIED = "VERIFIED"
PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
NOT_VERIFIED = "NOT_VERIFIED"


@dataclass(frozen=True)
class ChainRecord:
    """合同链中的一条原始记录（由 fmsave 或独立解析器提供）。"""

    club_uid: int | None = None
    club_name: str | None = None
    team_id: int | None = None
    wage: float | None = None
    start: date | None = None
    end: date | None = None
    has_terms: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "club_uid": self.club_uid,
            "club_name": self.club_name,
            "team_id": self.team_id,
            "wage": self.wage,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
            "has_terms": self.has_terms,
        }


@dataclass(frozen=True)
class ContractChainInput:
    """一名球员在存档中某一时点的合同视图。"""

    player_uid: int | None = None
    player_name: str | None = None
    club_uid: int | None = None
    club_name: str | None = None
    team_id: int | None = None
    wage: float | None = None
    start: date | None = None
    end: date | None = None
    kind: str | None = None
    clauses: tuple[str, ...] = ()
    event_count: int | None = None
    on_loan: bool | None = None
    loan_parent_club_uid: int | None = None
    loan_parent_club_name: str | None = None
    loan_start: date | None = None
    loan_end: date | None = None
    chain: tuple[ChainRecord, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "player_uid": self.player_uid,
            "player_name": self.player_name,
            "club_uid": self.club_uid,
            "club_name": self.club_name,
            "team_id": self.team_id,
            "wage": self.wage,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
            "kind": self.kind,
            "clauses": list(self.clauses),
            "event_count": self.event_count,
            "on_loan": self.on_loan,
            "loan_parent_club_uid": self.loan_parent_club_uid,
            "loan_parent_club_name": self.loan_parent_club_name,
            "loan_start": self.loan_start.isoformat() if self.loan_start else None,
            "loan_end": self.loan_end.isoformat() if self.loan_end else None,
            "chain": [record.to_dict() for record in self.chain],
        }


@dataclass(frozen=True)
class ContractEventDraft:
    """一条待持久化的事件；金额字段在合同链路线中永远为 ``None``。"""

    event_type: ContractEventType
    player_uid: int | None
    player_name: str | None
    from_club_uid: int | None
    from_club_name: str | None
    to_club_uid: int | None
    to_club_name: str | None
    event_date: date | None
    contract_start: date | None
    contract_end: date | None
    contract_kind: str | None
    wage: float | None
    clauses: tuple[str, ...]
    fee_amount: None = None
    fee_currency: None = None
    evidence_source: str = "fmsave.contracts.chain"
    derivation_rule: str = ""
    verification_status: str = NOT_VERIFIED
    chain_index: int | None = None
    raw_record: dict[str, Any] = field(default_factory=dict)
    reasons: tuple[str, ...] = ()

    @property
    def category(self) -> str:
        return EVENT_CATEGORY[self.event_type]

    @property
    def dedupe_basis(self) -> str:
        return "|".join(
            [
                str(self.player_uid),
                self.event_type.value,
                str(self.to_club_uid),
                self.contract_start.isoformat() if self.contract_start else "",
                self.contract_end.isoformat() if self.contract_end else "",
                str(self.chain_index if self.chain_index is not None else ""),
            ]
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type.value,
            "category": self.category,
            "player_uid": self.player_uid,
            "player_name": self.player_name,
            "from_club_uid": self.from_club_uid,
            "from_club_name": self.from_club_name,
            "to_club_uid": self.to_club_uid,
            "to_club_name": self.to_club_name,
            "event_date": self.event_date.isoformat() if self.event_date else None,
            "contract_start": self.contract_start.isoformat() if self.contract_start else None,
            "contract_end": self.contract_end.isoformat() if self.contract_end else None,
            "contract_kind": self.contract_kind,
            "wage": self.wage,
            "clauses": list(self.clauses),
            "fee_amount": self.fee_amount,
            "fee_currency": self.fee_currency,
            "evidence_source": self.evidence_source,
            "derivation_rule": self.derivation_rule,
            "verification_status": self.verification_status,
            "chain_index": self.chain_index,
            "raw_record": self.raw_record,
            "reasons": list(self.reasons),
        }


def _verification(
    item: ContractChainInput,
    *,
    known_player_uids: set[int] | None,
    known_club_uids: set[int] | None,
    require_club: bool,
    reasons: list[str],
) -> str:
    structural = True
    if item.player_uid is None:
        structural = False
        reasons.append("缺少球员 UID")
    elif known_player_uids is not None and item.player_uid not in known_player_uids:
        structural = False
        reasons.append("球员 UID 在球员表中不存在")
    if require_club:
        if item.club_uid is None:
            structural = False
            reasons.append("俱乐部未解析")
        elif known_club_uids is not None and item.club_uid not in known_club_uids:
            structural = False
            reasons.append("俱乐部 UID 在俱乐部表中不存在")
    if not structural:
        return NOT_VERIFIED
    reasons.append("身份字段可解析；数值仍来自 fmsave 标注为 unconfirmed 的读取结果")
    return PARTIALLY_VERIFIED


def _sorted_chain(chain: tuple[ChainRecord, ...]) -> tuple[list[int], bool]:
    """按开始日期排序，并返回原索引顺序；无日期的记录排最后。"""
    indexed = list(enumerate(chain))
    ordered = sorted(
        indexed,
        key=lambda pair: (
            pair[1].start is None,
            pair[1].start or date.max,
            pair[0],
        ),
    )
    order_disagrees = [pair[0] for pair in ordered] != list(range(len(chain)))
    return [pair[0] for pair in ordered], order_disagrees


def _same_start_burst_indexes(chain: tuple[ChainRecord, ...]) -> set[int]:
    """识别“同一天在多个不同俱乐部出现”的记录组。

    真实存档中确实存在这类记录（多为谈判/候选合同/租借记录的交叠），
    它们不能逐条转成“转会”或“连续注册”。出现 >= 3 个不同俱乐部时，
    整组标记为不可判定。
    """
    groups: dict[date, set[int]] = defaultdict(set)
    for index, record in enumerate(chain):
        if record.start is not None and record.club_uid is not None:
            groups[record.start].add(record.club_uid)
    burst_dates = {day for day, clubs in groups.items() if len(clubs) >= 3}
    return {index for index, record in enumerate(chain) if record.start in burst_dates}


def same_start_burst_indexes(chain: tuple[ChainRecord, ...]) -> set[int]:
    """公开的“同日多俱乐部交叠”检测，供验收脚本与诊断使用。"""
    return _same_start_burst_indexes(chain)


def derive_contract_events(
    item: ContractChainInput,
    *,
    game_date: date | None = None,
    known_player_uids: Iterable[int] | None = None,
    known_club_uids: Iterable[int] | None = None,
) -> list[ContractEventDraft]:
    """把一名球员的合同链转换为事件草稿。

    这是纯函数：不访问数据库、不读取文件。相同输入始终得到相同事件。
    """
    # 真实存档一次会调用 7 万多次；已经是 set 时不要再复制（否则退化为 O(n²)）。
    if known_player_uids is None:
        player_uids = None
    elif isinstance(known_player_uids, (set, frozenset)):
        player_uids = known_player_uids
    else:
        player_uids = set(known_player_uids)
    if known_club_uids is None:
        club_uids = None
    elif isinstance(known_club_uids, (set, frozenset)):
        club_uids = known_club_uids
    else:
        club_uids = set(known_club_uids)
    events: list[ContractEventDraft] = []

    order, order_disagrees = _sorted_chain(item.chain)
    bursts = _same_start_burst_indexes(item.chain)
    previous_record: ChainRecord | None = None
    previous_index: int | None = None

    for index in order:
        record = item.chain[index]
        record_view = ContractChainInput(
            player_uid=item.player_uid,
            player_name=item.player_name,
            club_uid=record.club_uid,
            club_name=record.club_name,
            team_id=record.team_id,
            wage=record.wage,
            start=record.start,
            end=record.end,
            kind=item.kind,
            clauses=item.clauses,
            event_count=item.event_count,
            on_loan=item.on_loan,
            loan_parent_club_uid=item.loan_parent_club_uid,
            loan_parent_club_name=item.loan_parent_club_name,
            loan_start=item.loan_start,
            loan_end=item.loan_end,
        )
        reasons: list[str] = []
        if order_disagrees:
            reasons.append("合同链原始顺序与开始日期顺序不一致，已按日期重排")
        if record.start is None:
            event_type = ContractEventType.UNKNOWN_EVENT
            reasons.append("链记录缺少开始日期，无法判定事件类型")
        elif index in bursts:
            event_type = ContractEventType.UNKNOWN_EVENT
            reasons.append(
                "同一天在多个不同俱乐部出现合同记录（谈判/候选/租借交叠），不判定为连续注册或转会"
            )
        elif game_date is not None and record.start > game_date:
            event_type = ContractEventType.PRE_CONTRACT_SIGNED
            reasons.append("合同开始日期晚于游戏日期，属于未来生效记录；预签约不等同已完成的转会")
        elif previous_record is not None and previous_record.club_uid == record.club_uid:
            if previous_record.start is None or (
                record.start is not None and record.start > previous_record.start
            ):
                if (
                    previous_record.end is None
                    or record.start is None
                    or record.start <= previous_record.end
                ):
                    event_type = ContractEventType.CONTRACT_RENEWED
                    reasons.append("同一俱乐部的后续合同记录，按续约处理")
                else:
                    event_type = ContractEventType.CONTRACT_STARTED
                    reasons.append("同一俱乐部但上一份合同已结束，按重新签约处理")
            else:
                event_type = ContractEventType.UNKNOWN_EVENT
                reasons.append("同一俱乐部的多条记录开始日期未推进，无法判定续约或重复记录")
        elif previous_record is not None:
            event_type = ContractEventType.CLUB_CHANGED
            reasons.append(
                "合同链显示俱乐部变化；这只能证明注册/合同关系变化，不能证明转会完成、金额或成交日期"
            )
        else:
            event_type = ContractEventType.CONTRACT_STARTED
            reasons.append("合同链中最早的一条记录，按合同开始处理")

        verification = _verification(
            record_view,
            known_player_uids=player_uids,
            known_club_uids=club_uids,
            require_club=event_type
            in {
                ContractEventType.CONTRACT_STARTED,
                ContractEventType.CONTRACT_RENEWED,
                ContractEventType.CLUB_CHANGED,
            },
            reasons=reasons,
        )
        events.append(
            ContractEventDraft(
                event_type=event_type,
                player_uid=item.player_uid,
                player_name=item.player_name,
                from_club_uid=previous_record.club_uid if previous_record else None,
                from_club_name=previous_record.club_name if previous_record else None,
                to_club_uid=record.club_uid,
                to_club_name=record.club_name,
                # 合同开始日期不是转会成交日期：事件日期保持未知。
                event_date=None,
                contract_start=record.start,
                contract_end=record.end,
                contract_kind=item.kind,
                wage=record.wage,
                clauses=item.clauses,
                evidence_source="fmsave.contracts.chain",
                derivation_rule=f"chain_record[{index}] -> {event_type.value}",
                verification_status=verification,
                chain_index=index,
                raw_record=record.to_dict(),
                reasons=tuple(reasons),
            )
        )
        previous_record = record
        previous_index = index

    # 合同结束：只依据链记录自身的结束日期，且不推断解约原因。
    for index, record in enumerate(item.chain):
        if record.end is None:
            continue
        if game_date is not None and record.end >= game_date:
            continue
        reasons = ["链记录的结束日期早于游戏日期，说明该合同已结束；无法区分到期与解约"]
        verification = _verification(
            ContractChainInput(
                player_uid=item.player_uid,
                player_name=item.player_name,
                club_uid=record.club_uid,
                club_name=record.club_name,
            ),
            known_player_uids=player_uids,
            known_club_uids=club_uids,
            require_club=True,
            reasons=reasons,
        )
        events.append(
            ContractEventDraft(
                event_type=ContractEventType.CONTRACT_TERMINATED,
                player_uid=item.player_uid,
                player_name=item.player_name,
                from_club_uid=record.club_uid,
                from_club_name=record.club_name,
                to_club_uid=None,
                to_club_name=None,
                event_date=None,
                contract_start=record.start,
                contract_end=record.end,
                contract_kind=item.kind,
                wage=record.wage,
                clauses=item.clauses,
                evidence_source="fmsave.contracts.chain",
                derivation_rule=f"chain_record[{index}].end < game_date -> CONTRACT_TERMINATED",
                verification_status=verification,
                chain_index=index,
                raw_record=record.to_dict(),
                reasons=tuple(reasons),
            )
        )

    # 租借：单独的贷款事件，绝不当作永久转会。
    if item.on_loan:
        reasons = ["存档标记该球员处于租借状态；租借不等同永久转会"]
        verification = _verification(
            ContractChainInput(
                player_uid=item.player_uid,
                player_name=item.player_name,
                club_uid=item.club_uid,
                club_name=item.club_name,
            ),
            known_player_uids=player_uids,
            known_club_uids=club_uids,
            require_club=True,
            reasons=reasons,
        )
        if item.loan_start is None:
            reasons.append("租借开始日期缺失")
        events.append(
            ContractEventDraft(
                event_type=ContractEventType.LOAN_STARTED,
                player_uid=item.player_uid,
                player_name=item.player_name,
                from_club_uid=item.loan_parent_club_uid,
                from_club_name=item.loan_parent_club_name,
                to_club_uid=item.club_uid,
                to_club_name=item.club_name,
                event_date=item.loan_start,
                contract_start=item.loan_start,
                contract_end=item.loan_end,
                contract_kind=item.kind,
                wage=item.wage,
                clauses=item.clauses,
                evidence_source="fmsave.contracts.loan",
                derivation_rule="on_loan=true -> LOAN_STARTED",
                verification_status=verification if item.loan_start else NOT_VERIFIED,
                chain_index=None,
                raw_record={
                    "on_loan": True,
                    "loan_parent_club_uid": item.loan_parent_club_uid,
                    "loan_start": item.loan_start.isoformat() if item.loan_start else None,
                    "loan_end": item.loan_end.isoformat() if item.loan_end else None,
                },
                reasons=tuple(reasons),
            )
        )
        if item.loan_end is not None and game_date is not None and item.loan_end < game_date:
            events.append(
                ContractEventDraft(
                    event_type=ContractEventType.LOAN_ENDED,
                    player_uid=item.player_uid,
                    player_name=item.player_name,
                    from_club_uid=item.club_uid,
                    from_club_name=item.club_name,
                    to_club_uid=item.loan_parent_club_uid,
                    to_club_name=item.loan_parent_club_name,
                    event_date=item.loan_end,
                    contract_start=item.loan_start,
                    contract_end=item.loan_end,
                    contract_kind=item.kind,
                    wage=item.wage,
                    clauses=item.clauses,
                    evidence_source="fmsave.contracts.loan",
                    derivation_rule="on_loan=true and loan_end < game_date -> LOAN_ENDED",
                    verification_status=PARTIALLY_VERIFIED,
                    chain_index=None,
                    raw_record={
                        "loan_start": item.loan_start.isoformat() if item.loan_start else None,
                        "loan_end": item.loan_end.isoformat() if item.loan_end else None,
                    },
                    reasons=("租借结束日期早于游戏日期",),
                )
            )

    # 没有链记录但有当前合同时，仍保留“合同存在”的事实，不做俱乐部变化推断。
    if not item.chain and (item.club_uid is not None or item.start is not None):
        reasons = ["没有可用合同链，仅记录当前合同字段"]
        verification = _verification(
            item,
            known_player_uids=player_uids,
            known_club_uids=club_uids,
            require_club=True,
            reasons=reasons,
        )
        events.append(
            ContractEventDraft(
                event_type=ContractEventType.CONTRACT_STARTED,
                player_uid=item.player_uid,
                player_name=item.player_name,
                from_club_uid=None,
                from_club_name=None,
                to_club_uid=item.club_uid,
                to_club_name=item.club_name,
                event_date=None,
                contract_start=item.start,
                contract_end=item.end,
                contract_kind=item.kind,
                wage=item.wage,
                clauses=item.clauses,
                evidence_source="fmsave.contracts",
                derivation_rule="current contract only -> CONTRACT_STARTED",
                verification_status=verification,
                chain_index=None,
                raw_record=item.to_dict(),
                reasons=tuple(reasons),
            )
        )

    # 同一球员同一天同一俱乐部同类型的重复事件只保留一条（合同链可能重复存储）。
    deduped: dict[str, ContractEventDraft] = {}
    for event in events:
        key = "|".join(
            [
                event.event_type.value,
                str(event.to_club_uid),
                event.contract_start.isoformat() if event.contract_start else "",
                event.contract_end.isoformat() if event.contract_end else "",
            ]
        )
        deduped.setdefault(key, event)
    return list(deduped.values())


def summarize_chains(
    items: Iterable[ContractChainInput], *, game_date: date | None = None
) -> dict[str, Any]:
    """字段完整性与合同链统计（用于真实存档验收报告）。

    所有比例的分母都明确写出；缺失字段一律按缺失计数，不按 0 处理。
    """
    items = list(items)
    total = len(items)
    with_chain = [item for item in items if item.chain]
    chain_records = sum(len(item.chain) for item in items)
    length_histogram = Counter(len(item.chain) for item in with_chain)
    event_histogram = Counter(
        "None" if item.event_count is None else str(item.event_count) for item in with_chain
    )

    field_counts = {
        "player_uid": sum(1 for item in with_chain if item.player_uid is not None),
        "player_name": sum(1 for item in with_chain if item.player_name),
        "club_uid": sum(1 for item in with_chain if item.club_uid is not None),
        "club_name": sum(1 for item in with_chain if item.club_name),
        "wage": sum(1 for item in with_chain if item.wage is not None),
        "start": sum(1 for item in with_chain if item.start is not None),
        "end": sum(1 for item in with_chain if item.end is not None),
        "kind": sum(1 for item in with_chain if item.kind is not None),
        "clauses": sum(1 for item in with_chain if item.clauses),
        "event_count": sum(1 for item in with_chain if item.event_count is not None),
        "loan_parent_club_uid": sum(
            1 for item in with_chain if item.loan_parent_club_uid is not None
        ),
    }
    field_ratio = {
        name: round(count / len(with_chain), 4) if with_chain else None
        for name, count in field_counts.items()
    }

    multi_club_players = sum(
        1
        for item in with_chain
        if len({record.club_uid for record in item.chain if record.club_uid is not None}) >= 2
    )
    multi_record_players = sum(1 for item in with_chain if len(item.chain) >= 2)
    loan_players = sum(1 for item in with_chain if item.on_loan)
    future_record_players = sum(
        1
        for item in with_chain
        if game_date is not None
        and any(record.start is not None and record.start > game_date for record in item.chain)
    )
    burst_players = sum(1 for item in with_chain if _same_start_burst_indexes(item.chain))
    order_disagreements = sum(1 for item in with_chain if _sorted_chain(item.chain)[1])
    records_without_club = sum(
        1 for item in items for record in item.chain if record.club_uid is None
    )
    records_without_start = sum(
        1 for item in items for record in item.chain if record.start is None
    )

    return {
        "players_total": total,
        "players_with_chain": len(with_chain),
        "chain_records_total": chain_records,
        "chain_length_histogram": {str(key): value for key, value in sorted(length_histogram.items())},
        "event_count_histogram": dict(sorted(event_histogram.items(), key=lambda kv: kv[0])),
        "field_counts": field_counts,
        "field_ratio": field_ratio,
        "multi_club_players": multi_club_players,
        "multi_record_players": multi_record_players,
        "loan_players": loan_players,
        "future_record_players": future_record_players,
        "same_start_burst_players": burst_players,
        "chain_order_disagreements": order_disagreements,
        "records_without_club": records_without_club,
        "records_without_start": records_without_start,
    }


def event_type_counts(events: Iterable[ContractEventDraft]) -> dict[str, int]:
    """按事件类型与类别汇总；转会类事件在合同链路线中必须为 0。"""
    counts = Counter(event.event_type.value for event in events)
    categories = Counter(event.category for event in events)
    return {
        "by_type": dict(sorted(counts.items())),
        "by_category": dict(sorted(categories.items())),
        "transfer_events_from_chain": sum(
            count
            for name, count in counts.items()
            if name in {ContractEventType.TRANSFER_AGREED.value, ContractEventType.TRANSFER_COMPLETED.value}
        ),
    }


__all__ = [
    "CHAIN_DERIVABLE_EVENTS",
    "ChainRecord",
    "ContractChainInput",
    "ContractEventDraft",
    "ContractEventType",
    "EVENT_CATEGORY",
    "NOT_VERIFIED",
    "PARTIALLY_VERIFIED",
    "VERIFIED",
    "derive_contract_events",
    "event_type_counts",
    "same_start_burst_indexes",
    "summarize_chains",
]
