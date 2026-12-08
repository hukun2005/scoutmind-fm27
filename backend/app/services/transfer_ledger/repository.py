"""账本入库：幂等 upsert，未读取字段保持 NULL。"""

from __future__ import annotations

import json
from datetime import date
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import (
    Club,
    FmSave,
    Player,
    PlayerInstance,
    Transfer,
    TransferClause,
    TransferLedgerRun,
    TransferPaymentInstallment,
    User,
)
from ...utils import normalize_name, utcnow
from .constants import (
    CLUB_LINK_SOURCE,
    LEDGER_ALGORITHM_VERSION,
    SOURCE_NAME,
    VERIFIED,
)
from .extractor import ExtractionResult, LedgerRecord


class TransferLedgerRepository:
    def __init__(self, db: Session) -> None:
        self.db = db
        # 同一批账本里同一个球员会出现多次；缓存避免逐笔查询。
        self._player_instances: dict[tuple[int, str], PlayerInstance] = {}
        #: 本次同步中由存档 players.club_uid 新绑定/修复的球员俱乐部数。
        self.identity_club_bound_count = 0
        # 供同步结果统计：本次解析到身份的转会数，以及新建的球员身份数。
        self.identity_linked_count = 0
        self.identity_created_count = 0

    # ---------------------------------------------------------------- 存档
    def ensure_save(self, name: str, *, game_build: str | None = None) -> FmSave:
        user = self.db.scalar(select(User).where(User.username == "local"))
        if user is None:
            user = User(username="local", display_name="本地用户")
            self.db.add(user)
            self.db.flush()
        save = self.db.scalar(
            select(FmSave).where(FmSave.user_id == user.id, FmSave.name == name)
        )
        if save is None:
            # 保证同一用户只有一条活动存档，避免多存档同时 is_active 造成读错存档。
            for other in self.db.scalars(select(FmSave).where(FmSave.user_id == user.id)):
                other.is_active = False
            save = FmSave(
                user_id=user.id,
                name=name,
                game_version="FM27",
                game_build=game_build,
                is_active=True,
            )
            self.db.add(save)
            self.db.flush()
        elif game_build and save.game_build != game_build:
            save.game_build = game_build
        return save

    def _ensure_club(
        self, fm_save_id: int, uid: str | None, name: str | None, nation_id: int | None
    ) -> Club | None:
        if not uid:
            return None
        club = self.db.scalar(
            select(Club).where(Club.fm_save_id == fm_save_id, Club.uid == str(uid))
        )
        if club is None:
            club = Club(
                fm_save_id=fm_save_id,
                uid=str(uid),
                name=name or f"club-{uid}",
                nation=None,
                league=None,
                source=SOURCE_NAME,
                confidence=1.0 if name else 0.3,
                external_ids_json=json.dumps(
                    {"nation_id": nation_id} if nation_id is not None else {},
                    ensure_ascii=False,
                ),
            )
            self.db.add(club)
            self.db.flush()
        else:
            if name and club.name != name:
                club.name = name
        return club

    def _ensure_player_instance(
        self, fm_save_id: int, uid: str, name: str
    ) -> tuple[PlayerInstance, bool]:
        """按 ``fm_save_id + player_uid`` 幂等注册球员身份。

        账本只提供游戏原始 UID 与姓名，不提供生日/属性；这里只登记这两个真实值，
        不推测任何球员属性。同名不同 UID 视为不同身份，绝不按姓名合并。
        """
        key = (fm_save_id, uid)
        cached = self._player_instances.get(key)
        if cached is not None:
            return cached, False
        instance = self.db.scalar(
            select(PlayerInstance).where(
                PlayerInstance.fm_save_id == fm_save_id,
                PlayerInstance.save_local_uid == uid,
                PlayerInstance.uid_occurrence == 0,
            )
        )
        created = False
        if instance is None:
            full_name = name.strip()[:128] or f"player-{uid}"
            # normalize_name 会丢弃非拉丁字符；中文名回退到原值小写，避免空键造成误匹配。
            normalized = normalize_name(full_name) or full_name.lower()
            player = Player(full_name=full_name, normalized_name=normalized[:128])
            self.db.add(player)
            self.db.flush()
            instance = PlayerInstance(
                player_id=player.id,
                fm_save_id=fm_save_id,
                save_local_uid=uid,
                uid_occurrence=0,
                last_seen_at=utcnow(),
            )
            self.db.add(instance)
            self.db.flush()
            created = True
            self.identity_created_count += 1
        self._player_instances[key] = instance
        return instance, created

    def _bind_current_club(
        self, fm_save_id: int, instance: PlayerInstance, record: LedgerRecord
    ) -> Club | None:
        """用存档 players 表给出的真实 club_uid 绑定当前俱乐部。

        只补空值和修复悬空/跨存档引用，不覆盖本存档内已验证的关联；
        没有 club_uid 时保持 NULL，绝不用买方/卖方或姓名猜测。
        """
        uid = record.player_current_club_uid
        if not uid:
            return None
        if instance.club_id is not None:
            existing = self.db.get(Club, instance.club_id)
            if existing is not None and existing.fm_save_id == fm_save_id:
                return existing
        club = self._ensure_club(
            fm_save_id, uid, record.player_current_club_name, record.player_current_club_nation_id
        )
        if club is None:
            return None
        instance.club_id = club.id
        instance.club_link_source = CLUB_LINK_SOURCE
        instance.club_linked_at = utcnow()
        self.identity_club_bound_count += 1
        return club

    # --------------------------------------------------------------- 交易
    def _existing_source_ids(self, fm_save_id: int, ids: Iterable[str]) -> set[str]:
        id_list = list(ids)
        if not id_list:
            return set()
        found: set[str] = set()
        for start in range(0, len(id_list), 500):
            chunk = id_list[start : start + 500]
            rows = self.db.scalars(
                select(Transfer.source_record_id).where(
                    Transfer.fm_save_id == fm_save_id,
                    Transfer.source_record_id.in_(chunk),
                )
            )
            found.update(str(value) for value in rows)
        return found

    def upsert_record(
        self, fm_save_id: int, record: LedgerRecord, *, game_date: date | None, schema: int | None
    ) -> tuple[Transfer, bool]:
        from_club = self._ensure_club(
            fm_save_id, record.seller_club_uid, record.seller_club_name, record.seller_nation_id
        )
        to_club = self._ensure_club(
            fm_save_id, record.buyer_club_uid, record.buyer_club_name, record.buyer_nation_id
        )
        transfer = self.db.scalar(
            select(Transfer).where(
                Transfer.fm_save_id == fm_save_id,
                Transfer.source_record_id == record.source_record_id,
            )
        )
        created = transfer is None
        # 账本内部使用大写常量（FREE/LOAN/PERMANENT），落库统一为小写，
        # 与既有导入器、统计口径和前端枚举保持一致；否则 FREE/LOAN 会被
        # 计入成交价格统计，并被前端当成未知类型。
        wire_type = (record.transfer_type or "").strip().lower()
        if transfer is None:
            transfer = Transfer(
                fm_save_id=fm_save_id,
                source_record_id=record.source_record_id,
                player_name=record.player_name or (
                    f"player-{record.player_uid}" if record.player_uid else "unknown-player"
                ),
                transfer_type=wire_type,
                status=record.transaction_status,
                transfer_date=record.transfer_date or game_date or date(1900, 1, 1),
                source=SOURCE_NAME,
            )
            self.db.add(transfer)
        transfer.player_name = record.player_name or transfer.player_name
        transfer.transfer_type = wire_type
        transfer.status = record.transaction_status
        if record.transfer_date is not None:
            transfer.transfer_date = record.transfer_date
        transfer.from_club_id = from_club.id if from_club is not None else None
        transfer.to_club_id = to_club.id if to_club is not None else None
        transfer.from_club_name = record.seller_club_name
        transfer.to_club_name = record.buyer_club_name
        transfer.player_uid = record.player_uid
        transfer.from_club_uid = record.seller_club_uid
        transfer.to_club_uid = record.buyer_club_uid
        transfer.raw_status_code = record.raw_status_code
        transfer.record_kind = record.record_kind
        transfer.section_schema = schema
        transfer.game_date = game_date
        transfer.terms_status = record.terms_status
        transfer.verification_status = record.verification
        transfer.learning_eligible = record.learning_eligible
        transfer.confidence = (
            1.0 if record.verification == VERIFIED else 0.6 if record.verification.startswith("PARTIAL") else 0.2
        )
        # 账本本身不声明币种；只在没有更可靠来源时标记 UNKNOWN，
        # 不覆盖其他导入器/人工验证已经写入的币种。
        # 必须先于身份登记：登记身份会 flush，flush 会让模型的 EUR 默认值生效。
        if not transfer.currency:
            transfer.currency = "UNKNOWN"
        # 只有同时具备原始 UID 与真实姓名时才登记身份；缺失身份的交易保持 NULL，
        # 后续 AI 学习会明确跳过，而不是凭空补一个球员。
        if record.player_uid and record.player_name:
            instance, _ = self._ensure_player_instance(
                fm_save_id, str(record.player_uid)[:64], record.player_name
            )
            transfer.player_instance_id = instance.id
            self.identity_linked_count += 1
            self._bind_current_club(fm_save_id, instance, record)
        if record.record_kind == 2:
            if record.fee_raw is not None and record.fee_raw > 0:
                transfer.base_fee = float(record.fee_raw)
                transfer.fee_raw = str(record.fee_raw)
            elif record.transfer_type == "FREE":
                # 只有具备真实免费转会证据的类型才写 0；FREE_UNVERIFIED 不是证据。
                transfer.base_fee = 0.0
                transfer.fee_raw = "0"
            else:
                # 未知/未记录费用一律 NULL，禁止用 0 冒充已知金额（任务书 §5.3）。
                transfer.base_fee = None
                transfer.fee_raw = str(record.fee_raw) if record.fee_raw is not None else None
        else:
            transfer.base_fee = None
            transfer.loan_fee = None
        transfer.effective_fee = transfer.base_fee
        transfer.player_age_at_transfer = record.player_age
        transfer.raw_payload_json = json.dumps(
            {
                **record.raw_payload,
                "fee_state": getattr(record, "fee_state", None),
                "fee_currency_basis": "SAVE_BASE_CURRENCY",
                "ledger_algorithm": LEDGER_ALGORITHM_VERSION,
            },
            ensure_ascii=False,
            default=str,
        )
        self.db.flush()
        return transfer, created

    def upsert_clauses(self, fm_save_id: int, transfer: Transfer, record: LedgerRecord) -> int:
        written = 0
        for clause in record.clauses:
            clause_verification = (
                clause.verification_status
                if record.verification == VERIFIED
                else "PARTIALLY_VERIFIED"
            )
            row = self.db.scalar(
                select(TransferClause).where(
                    TransferClause.fm_save_id == fm_save_id,
                    TransferClause.dedupe_key == clause.dedupe_key,
                )
            )
            if row is None:
                row = TransferClause(
                    fm_save_id=fm_save_id,
                    dedupe_key=clause.dedupe_key,
                    clause_type=clause.clause_type,
                    source=SOURCE_NAME,
                )
                self.db.add(row)
            row.transfer_id = transfer.id
            row.clause_type = clause.clause_type
            row.amount = clause.amount
            row.percentage = clause.percentage
            # 条款币种在 FM27 存档中不可读；保留已有可靠币种，不被重新扫描清空。
            row.trigger_condition = clause.trigger_condition
            row.mandatory = clause.mandatory
            row.conditional = clause.conditional
            row.confidence = 1.0 if clause_verification == "VERIFIED" else 0.5
            row.verification_status = clause_verification
            row.raw_value = clause.raw_value
            row.evidence_json = json.dumps(
                {
                    "source_record_id": record.source_record_id,
                    "raw_status_code": record.raw_status_code,
                    "terms_status": record.terms_status,
                },
                ensure_ascii=False,
            )
            written += 1
        self.db.flush()
        return written

    def upsert_installments(self, fm_save_id: int, transfer: Transfer, record: LedgerRecord) -> int:
        written = 0
        for item in record.installments:
            row = self.db.scalar(
                select(TransferPaymentInstallment).where(
                    TransferPaymentInstallment.fm_save_id == fm_save_id,
                    TransferPaymentInstallment.dedupe_key == item.dedupe_key,
                )
            )
            if row is None:
                row = TransferPaymentInstallment(
                    fm_save_id=fm_save_id,
                    dedupe_key=item.dedupe_key,
                    transfer_id=transfer.id,
                    installment_index=item.installment_index,
                )
                self.db.add(row)
            row.transfer_id = transfer.id
            row.installment_index = item.installment_index
            row.installment_count = item.installment_count
            row.interval_months = item.interval_months
            row.amount = item.amount
            # 分期币种同样不可读；保留已有可靠值。
            row.due_date = None
            row.paid_amount = None
            row.paid_date = None
            row.status = item.status
            row.schedule_basis = item.schedule_basis
            row.source_record_id = record.source_record_id
            written += 1
        self.db.flush()
        return written

    # ------------------------------------------------------------- 运行记录
    def record_run(
        self,
        fm_save_id: int,
        result: ExtractionResult,
        *,
        run_key: str,
        coverage: dict[str, object],
        save_scope_key: str | None = None,
        status: str = "COMPLETED",
    ) -> TransferLedgerRun:
        row = self.db.scalar(
            select(TransferLedgerRun).where(
                TransferLedgerRun.fm_save_id == fm_save_id,
                TransferLedgerRun.run_key == run_key,
            )
        )
        if row is None:
            row = TransferLedgerRun(fm_save_id=fm_save_id, run_key=run_key)
            self.db.add(row)
        summary = result.summary()
        row.save_scope_key = save_scope_key
        row.game_build = result.build
        row.game_date = result.game_date
        row.section_schema = result.schema
        row.rows_total = result.rows_total
        row.rows_parsed = result.parsed_rows
        row.rows_completed = int(summary["completed"])
        row.rows_pending = int(summary["pending"])
        row.rows_other = result.parsed_rows - len(result.records)
        row.transactions_verified = int(summary["verified"])
        row.transactions_partial = int(summary["partially_verified"])
        row.transactions_unverified = int(summary["unverified"])
        row.clauses_total = int(summary["clauses"])
        row.installments_total = int(summary["installments"])
        row.coverage_json = json.dumps(coverage, ensure_ascii=False, default=str)
        row.evidence_json = json.dumps(result.summary(), ensure_ascii=False, default=str)
        row.status = status
        row.finished_at = utcnow()
        self.db.flush()
        return row
