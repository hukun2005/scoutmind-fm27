"""从真实存档提取账本记录（只读、确定性、可复核）。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from ..fm27_transfer_forensics.constants import (
    KIND_LOAN,
    KIND_PERMANENT,
    status_semantics,
)
from ..fm27_transfer_forensics.save_section_scanner import read_section, section_schema
from ..fm27_transfer_forensics.schema_registry import resolve_profile
from ..fm27_transfer_forensics.transfer_clause_discovery import discover_clauses, expand_installments
from ..fm27_transfer_forensics.transfer_record_discovery import RawTransferRow, walk_transfer_rows
from .constants import (
    PARTIALLY_VERIFIED,
    STATUS_COMPLETED,
    STATUS_PENDING,
    TRANSFER_FREE,
    TRANSFER_FREE_UNVERIFIED,
    TRANSFER_LOAN,
    TRANSFER_PERMANENT,
    UNVERIFIED,
    VERIFIED,
)
from .identity_resolver import SaveIdentityResolver

MISSING_REFERENCE = 0xFFFFFFFF

#: V6.5.1 解析器版本：写入每条原始观测，供后续重新解析时区分版本。
TRANSFER_PARSER_VERSION = "v6.5.1"


@dataclass(frozen=True, slots=True)
class LedgerClause:
    clause_type: str
    amount: float | None
    percentage: float | None
    trigger_condition: str | None
    mandatory: bool
    conditional: bool
    raw_value: str | None
    verification_status: str
    dedupe_key: str


@dataclass(frozen=True, slots=True)
class LedgerInstallment:
    installment_index: int
    installment_count: int | None
    interval_months: int | None
    amount: float | None
    status: str
    schedule_basis: str
    dedupe_key: str


@dataclass
class LedgerRecord:
    source_record_id: str
    ordinal: int
    player_uid: str | None
    player_name: str | None
    player_age: int | None
    buyer_team_id: int | None
    buyer_club_uid: str | None
    buyer_club_name: str | None
    buyer_nation_id: int | None
    seller_team_id: int | None
    seller_club_uid: str | None
    seller_club_name: str | None
    seller_nation_id: int | None
    record_kind: int
    raw_status_code: int
    transfer_type: str
    transaction_status: str
    verification: str
    verification_reasons: list[str]
    fee_raw: int | None
    transfer_date: date | None
    submitted_on: date | None
    terms_status: str
    #: 费用语义（V6.5）：KNOWN / UNRECORDED / UNKNOWN / NOT_APPLICABLE。
    #: 未知费用绝不能当成 0 写入 ``base_fee``。
    fee_state: str = "UNKNOWN"
    clauses: list[LedgerClause] = field(default_factory=list)
    installments: list[LedgerInstallment] = field(default_factory=list)
    #: 存档 ``players`` 表直接给出的“当前俱乐部”引用；用于绑定 PlayerInstance.club_id。
    #: 缺失时必须保持 None，不得用买方/卖方或姓名猜测代替。
    player_current_club_uid: str | None = None
    player_current_club_name: str | None = None
    player_current_club_nation_id: int | None = None
    raw_payload: dict[str, object] = field(default_factory=dict)
    #: V6.5.1 无损原始证据（不进入 to_dict，避免日志膨胀）。
    row_offset: int = 0
    row_length: int = 0
    row_bytes: bytes = b""
    row_schema: int | None = None
    clause_block_offset: int | None = None
    clause_block_length: int | None = None

    @property
    def learning_eligible(self) -> bool:
        return (
            self.verification == VERIFIED
            and self.transaction_status == STATUS_COMPLETED
            and self.record_kind in (KIND_PERMANENT, KIND_LOAN)
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "source_record_id": self.source_record_id,
            "ordinal": self.ordinal,
            "player_uid": self.player_uid,
            "player_name": self.player_name,
            "buyer_club_uid": self.buyer_club_uid,
            "buyer_club_name": self.buyer_club_name,
            "seller_club_uid": self.seller_club_uid,
            "seller_club_name": self.seller_club_name,
            "record_kind": self.record_kind,
            "raw_status_code": self.raw_status_code,
            "transfer_type": self.transfer_type,
            "transaction_status": self.transaction_status,
            "verification": self.verification,
            "verification_reasons": list(self.verification_reasons),
            "fee_raw": self.fee_raw,
            "fee_state": self.fee_state,
            "transfer_date": str(self.transfer_date) if self.transfer_date else None,
            "terms_status": self.terms_status,
            "clause_count": len(self.clauses),
            "installment_count": len(self.installments),
            "learning_eligible": self.learning_eligible,
        }


@dataclass(frozen=True, slots=True)
class ObservationRecord:
    """轻量原始观测记录（V6.5）。

    用于把**尚未完成**的报价/谈判/取消行也永久写入原始账本，避免
    “只捕获已完成交易、窗口结束后报价证据丢失”。不进入 ``transfer_history``。
    """

    source_record_id: str
    ordinal: int
    transaction_status: str
    player_uid: str | None
    buyer_club_uid: str | None
    seller_club_uid: str | None
    transfer_type: str
    fee_raw: int | None
    fee_state: str
    verification: str
    raw_payload: dict[str, object]
    terms_status: str = "TERMS_NOT_STORED"
    clauses: tuple[LedgerClause, ...] = ()
    installments: tuple[LedgerInstallment, ...] = ()
    row_offset: int = 0
    row_length: int = 0
    row_bytes: bytes = b""
    row_schema: int | None = None
    clause_block_offset: int | None = None
    clause_block_length: int | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "source_record_id": self.source_record_id,
            "ordinal": self.ordinal,
            "transaction_status": self.transaction_status,
            "player_uid": self.player_uid,
            "buyer_club_uid": self.buyer_club_uid,
            "seller_club_uid": self.seller_club_uid,
            "transfer_type": self.transfer_type,
            "fee_raw": self.fee_raw,
            "fee_state": self.fee_state,
            "verification": self.verification,
            "terms_status": self.terms_status,
            "clause_count": len(self.clauses),
            "installment_count": len(self.installments),
            "row_offset": self.row_offset,
            "row_length": self.row_length,
            "row_schema": self.row_schema,
        }


@dataclass
class ExtractionResult:
    build: str | None
    game_date: date | None
    schema: int | None
    gate_state: str
    gate_reason: str | None
    rows_total: int
    parsed_rows: int
    empty_slots: int
    kind_counts: dict[int, int]
    status_counts: dict[int, int]
    records: list[LedgerRecord]
    skipped_by_status: dict[int, int]
    clause_state_counts: dict[str, int]
    warnings: list[str] = field(default_factory=list)
    #: V6.5：所有可识别转会行（含未完成报价/谈判/取消）的原始观测记录，
    #: 供永久原始账本「先捕获后清空」；``records`` 仍只含已完成/待生效交易。
    observation_records: list[ObservationRecord] = field(default_factory=list)
    #: V4.5.7 逐层审计：未入库原因必须可解释、可追溯。
    non_transfer_rows: int = 0
    unreadable_transfer_rows: int = 0
    duplicate_source_ids: int = 0
    missing_player_uid: int = 0
    missing_buyer_uid: int = 0
    missing_seller_uid: int = 0
    learning_eligible_records: int = 0
    #: V6.5.1：无损证据来源与解析器版本。
    section_name: str = "transfer_man"
    parser_version: str = TRANSFER_PARSER_VERSION

    def summary(self) -> dict[str, object]:
        verified = sum(1 for r in self.records if r.verification == VERIFIED)
        partial = sum(1 for r in self.records if r.verification == PARTIALLY_VERIFIED)
        unverified = sum(1 for r in self.records if r.verification == UNVERIFIED)
        completed = sum(
            1 for r in self.records if r.transaction_status == STATUS_COMPLETED
        )
        pending = sum(1 for r in self.records if r.transaction_status == STATUS_PENDING)
        return {
            "build": self.build,
            "game_date": str(self.game_date) if self.game_date else None,
            "schema": self.schema,
            "gate_state": self.gate_state,
            "gate_reason": self.gate_reason,
            "rows_total": self.rows_total,
            "parsed_rows": self.parsed_rows,
            "empty_slots": self.empty_slots,
            "kind_counts": dict(self.kind_counts),
            "status_counts": dict(self.status_counts),
            "stored_transactions": len(self.records),
            "completed": completed,
            "pending": pending,
            "verified": verified,
            "partially_verified": partial,
            "unverified": unverified,
            "clauses": sum(len(r.clauses) for r in self.records),
            "installments": sum(len(r.installments) for r in self.records),
            "clause_state_counts": dict(self.clause_state_counts),
            "skipped_by_status": dict(self.skipped_by_status),
            "non_transfer_rows": self.non_transfer_rows,
            "unreadable_transfer_rows": self.unreadable_transfer_rows,
            "duplicate_source_ids": self.duplicate_source_ids,
            "missing_player_uid": self.missing_player_uid,
            "missing_buyer_uid": self.missing_buyer_uid,
            "missing_seller_uid": self.missing_seller_uid,
            "learning_eligible_records": self.learning_eligible_records,
            "warnings": list(self.warnings),
        }


def _source_id(row: RawTransferRow, player_uid: str | None, buyer_uid: str | None, seller_uid: str | None) -> str:
    basis = "|".join(
        str(value)
        for value in (
            player_uid or row.person_selector,
            buyer_uid or row.buyer_team_id,
            seller_uid or row.seller_team_id,
            row.transfer_date,
            row.fee_raw,
            row.kind,
        )
    )
    return "tm-" + hashlib.sha256(basis.encode("utf-8")).hexdigest()[:24]


def _assess(
    row: RawTransferRow,
    *,
    player_uid: str | None,
    buyer_uid: str | None,
    seller_uid: str | None,
    seller_missing: bool,
    transaction_status: str,
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if row.kind not in (KIND_PERMANENT, KIND_LOAN):
        return UNVERIFIED, ["非转会行类型，不进入账本"]
    if transaction_status == STATUS_PENDING:
        return PARTIALLY_VERIFIED, ["状态 19：未来/待生效交易，未完成"]
    if transaction_status != STATUS_COMPLETED:
        return UNVERIFIED, ["状态码未验证"]
    if not player_uid:
        reasons.append("球员选择子未解析到 UID")
    if not buyer_uid:
        reasons.append("买方 team_id 未解析到俱乐部 UID")
    if not seller_missing and not seller_uid:
        reasons.append("卖方 team_id 未解析到俱乐部 UID")
    if row.transfer_date is None:
        reasons.append("交易日期缺失")
    if reasons:
        return PARTIALLY_VERIFIED, reasons
    return VERIFIED, ["球员/买卖双方/日期均可解析"]


def _terms_status(row: RawTransferRow) -> str:
    """条款读取状态以行内真实解析结果为准。

    V4.5.6 起租借行（kind=3）也解析条款块，因此不再对租借统一标记 INACCESSIBLE；
    无条款块的行返回 NOT_STORED（不代表没有条款）。
    """
    return row.terms.status


FEE_STATE_KNOWN = "KNOWN"
FEE_STATE_UNRECORDED = "UNRECORDED"
FEE_STATE_UNKNOWN = "UNKNOWN"
FEE_STATE_NOT_APPLICABLE = "NOT_APPLICABLE"


def _fee_state(row: RawTransferRow, *, seller_missing: bool) -> str:
    """判断费用字段语义，禁止把未知费用写成 0。

    * 永久转会且 ``fee_raw > 0`` → ``KNOWN``（原始字段真实存在）；
    * 永久转会 ``fee_raw == 0`` 且无卖方 → ``UNRECORDED``（多为自由身/未记录，
      但缺少合同到期证据，不能确认为免费转会）；
    * 永久转会 ``fee_raw == 0`` 且有卖方 → ``UNKNOWN``（存档未给出成交价）；
    * 租借/其他 → ``NOT_APPLICABLE``（租借费用另由条款块表达）。
    """

    if row.kind != 2:
        return FEE_STATE_NOT_APPLICABLE
    if row.fee_raw is None:
        return FEE_STATE_UNKNOWN
    if row.fee_raw > 0:
        return FEE_STATE_KNOWN
    return FEE_STATE_UNRECORDED if seller_missing else FEE_STATE_UNKNOWN


def _clauses_for_row(
    row: Any, source_id: str
) -> tuple[str, list[LedgerClause], list[LedgerInstallment]]:
    """把一行的条款块转成持久化条款与分期（所有生命周期共用）。"""

    terms_status = _terms_status(row)
    discovered = discover_clauses(row, source_id)
    clauses = [
        LedgerClause(
            clause_type=item.clause_type,
            amount=item.amount,
            percentage=item.percentage,
            trigger_condition=item.trigger_condition,
            mandatory=item.mandatory,
            conditional=item.conditional,
            raw_value=item.raw_value,
            verification_status=item.verification_status,
            dedupe_key=item.dedupe_key,
        )
        for item in discovered
    ]
    installments: list[LedgerInstallment] = []
    for clause in discovered:
        for item in expand_installments(
            clause, transfer_date=row.transfer_date, source_record_id=source_id
        ):
            installments.append(
                LedgerInstallment(
                    installment_index=int(item["installment_index"]),
                    installment_count=item.get("installment_count"),
                    interval_months=item.get("interval_months"),
                    amount=item.get("amount"),
                    status=str(item.get("status", "UNKNOWN")),
                    schedule_basis=str(item.get("schedule_basis", "STORED")),
                    dedupe_key=str(item["dedupe_key"]),
                )
            )
    return terms_status, clauses, installments


def extract_from_save(save_path: str | Path) -> ExtractionResult:
    """提取一个真实存档的账本记录。"""

    path = Path(save_path)
    data = read_section(path, "transfer_man")
    schema = section_schema(data)
    walk = walk_transfer_rows(data)

    resolver = SaveIdentityResolver(path)
    warnings: list[str] = []
    try:
        gate_state = "OPEN"
        gate_reason: str | None = None
        try:
            resolve_profile(resolver.build, schema)
        except Exception as exc:  # noqa: BLE001
            gate_state = "CLOSED"
            gate_reason = str(exc)
            warnings.append(f"版本闸门关闭：{exc}")

        records: list[LedgerRecord] = []
        skipped_by_status: dict[int, int] = {}
        clause_state_counts: dict[str, int] = {}
        if gate_state == "OPEN":
            for row in walk.rows:
                if not row.fields_available or row.status_code is None:
                    continue
                semantics = status_semantics(row.status_code)
                if semantics.status not in ("COMPLETED", "PENDING"):
                    skipped_by_status[row.status_code] = skipped_by_status.get(row.status_code, 0) + 1
                    continue
                status = semantics.status.lower()
                player_uid = (
                    resolver.player_uid_for_selector(row.person_selector)
                    if row.person_selector
                    else None
                )
                current_club_uid = resolver.player_current_club_uid(player_uid)
                buyer_uid = resolver.club_uid_for_team(row.buyer_team_id)
                seller_missing = row.seller_team_id in (0, MISSING_REFERENCE)
                seller_uid = None if seller_missing else resolver.club_uid_for_team(row.seller_team_id)
                verification, reasons = _assess(
                    row,
                    player_uid=player_uid,
                    buyer_uid=buyer_uid,
                    seller_uid=seller_uid,
                    seller_missing=seller_missing,
                    transaction_status=status,
                )
                if row.kind == KIND_LOAN:
                    transfer_type = TRANSFER_LOAN
                elif seller_missing and (row.fee_raw or 0) == 0:
                    # 任务书 4.4：卖方缺失/费用为 0 不能直接确认自由转会。
                    # 只有存在明确的合同到期/解约证据时才可标记 FREE；
                    # 当前存档行不含该类证据，因此一律标记为“未确认”。
                    transfer_type = TRANSFER_FREE_UNVERIFIED
                else:
                    transfer_type = TRANSFER_PERMANENT
                source_id = _source_id(row, player_uid, buyer_uid, seller_uid)
                terms_status, clauses, installments = _clauses_for_row(row, source_id)
                clause_state_counts[terms_status] = clause_state_counts.get(terms_status, 0) + 1
                fee = row.fee_raw if row.kind == KIND_PERMANENT else None
                records.append(
                    LedgerRecord(
                        source_record_id=source_id,
                        ordinal=row.ordinal,
                        player_uid=player_uid,
                        player_name=resolver.player_name(player_uid),
                        player_age=resolver.player_age(player_uid),
                        buyer_team_id=row.buyer_team_id,
                        buyer_club_uid=buyer_uid,
                        buyer_club_name=resolver.club_name(buyer_uid),
                        buyer_nation_id=resolver.club_nation_id(buyer_uid),
                        seller_team_id=row.seller_team_id,
                        seller_club_uid=seller_uid,
                        seller_club_name=resolver.club_name(seller_uid),
                        seller_nation_id=resolver.club_nation_id(seller_uid),
                        record_kind=row.kind,
                        raw_status_code=row.status_code,
                        transfer_type=transfer_type,
                        transaction_status=status,
                        verification=verification,
                        verification_reasons=reasons,
                        fee_raw=fee,
                        fee_state=_fee_state(row, seller_missing=seller_missing),
                        transfer_date=row.transfer_date,
                        submitted_on=row.submitted_on,
                        terms_status=terms_status,
                        clauses=clauses,
                        installments=installments,
                        row_offset=row.offset,
                        row_length=row.row_size,
                        row_bytes=row.row_bytes,
                        row_schema=walk.schema,
                        clause_block_offset=row.terms.block_offset,
                        clause_block_length=row.terms.block_length,
                        player_current_club_uid=current_club_uid,
                        player_current_club_name=resolver.club_name(current_club_uid),
                        player_current_club_nation_id=resolver.club_nation_id(current_club_uid),
                        raw_payload={
                            "row_sha256": row.row_sha256,
                            "row_size": row.row_size,
                            "person_selector": row.person_selector,
                            "registration_team_id": row.registration_team_id,
                            "terms_status": terms_status,
                            "terms_error": row.terms.error,
                            "terms_parsed_lists": list(row.terms.parsed_lists),
                            "terms_extra_bonus_items": len(row.terms.extra_bonuses),
                            "terms_dated_bonus_items": len(row.terms.dated_bonus_terms),
                            "terms_extra_31_items": len(row.terms.extra_terms_31),
                            "terms_extended_items": len(row.terms.extended_terms),
                            "loan_future_term_blocks": len(row.terms.loan_future_terms),
                            "fee_unit": "raw",
                            "currency": "UNKNOWN",
                        },
                    )
                )
        observation_records: list[ObservationRecord] = list(records)
        if gate_state == "OPEN":
            seen_observation_ids = {r.source_record_id for r in records}
            for row in walk.rows:
                if not row.fields_available or row.status_code is None:
                    continue
                if row.kind not in (KIND_PERMANENT, KIND_LOAN):
                    continue
                semantics = status_semantics(row.status_code)
                if semantics.status in ("COMPLETED", "PENDING"):
                    continue
                player_uid = (
                    resolver.player_uid_for_selector(row.person_selector)
                    if row.person_selector
                    else None
                )
                buyer_uid = resolver.club_uid_for_team(row.buyer_team_id)
                seller_missing = row.seller_team_id in (0, MISSING_REFERENCE)
                seller_uid = (
                    None if seller_missing else resolver.club_uid_for_team(row.seller_team_id)
                )
                if row.kind == KIND_LOAN:
                    transfer_type = TRANSFER_LOAN
                elif seller_missing and (row.fee_raw or 0) == 0:
                    transfer_type = TRANSFER_FREE_UNVERIFIED
                else:
                    transfer_type = TRANSFER_PERMANENT
                source_id = _source_id(row, player_uid, buyer_uid, seller_uid)
                if source_id in seen_observation_ids:
                    continue
                seen_observation_ids.add(source_id)
                terms_status, clause_items, installment_items = _clauses_for_row(row, source_id)
                observation_records.append(
                    ObservationRecord(
                        source_record_id=source_id,
                        ordinal=row.ordinal,
                        transaction_status=semantics.status.lower(),
                        player_uid=player_uid,
                        buyer_club_uid=buyer_uid,
                        seller_club_uid=seller_uid,
                        transfer_type=transfer_type,
                        fee_raw=row.fee_raw if row.kind == KIND_PERMANENT else None,
                        fee_state=_fee_state(row, seller_missing=seller_missing),
                        verification="UNVERIFIED",
                        raw_payload={
                            "row_sha256": row.row_sha256,
                            "row_size": row.row_size,
                            "person_selector": row.person_selector,
                            "raw_status_code": row.status_code,
                            "status_semantics": semantics.status,
                            "terms_status": terms_status,
                            "terms_error": row.terms.error,
                            "terms_parsed_lists": list(row.terms.parsed_lists),
                            "fee_unit": "raw",
                            "currency": "UNKNOWN",
                            "observation_only": True,
                        },
                        terms_status=terms_status,
                        clauses=tuple(clause_items),
                        installments=tuple(installment_items),
                        row_offset=row.offset,
                        row_length=row.row_size,
                        row_bytes=row.row_bytes,
                        row_schema=walk.schema,
                        clause_block_offset=row.terms.block_offset,
                        clause_block_length=row.terms.block_length,
                    )
                )
        counts: dict[int, int] = {}
        for row in walk.rows:
            if row.status_code is not None:
                counts[row.status_code] = counts.get(row.status_code, 0) + 1
        duplicate_source_ids = len(records) - len({r.source_record_id for r in records})
        missing_player_uid = sum(1 for r in records if not r.player_uid)
        missing_buyer_uid = sum(1 for r in records if not r.buyer_club_uid)
        missing_seller_uid = sum(
            1
            for r in records
            if not r.seller_club_uid
            and r.seller_team_id not in (0, MISSING_REFERENCE)
        )
        learning_eligible_records = sum(1 for r in records if r.learning_eligible)
        return ExtractionResult(
            build=resolver.build,
            game_date=resolver.game_date,
            schema=schema,
            gate_state=gate_state,
            gate_reason=gate_reason,
            rows_total=walk.declared_rows,
            parsed_rows=walk.parsed_rows,
            empty_slots=walk.empty_slots,
            kind_counts=walk.kind_counts(),
            status_counts=counts,
            records=records,
            skipped_by_status=skipped_by_status,
            clause_state_counts=clause_state_counts,
            warnings=warnings,
            observation_records=observation_records,
            non_transfer_rows=walk.non_transfer_rows,
            unreadable_transfer_rows=walk.unreadable_transfer_rows,
            duplicate_source_ids=duplicate_source_ids,
            missing_player_uid=missing_player_uid,
            missing_buyer_uid=missing_buyer_uid,
            missing_seller_uid=missing_seller_uid,
            learning_eligible_records=learning_eligible_records,
        )
    finally:
        resolver.close()
