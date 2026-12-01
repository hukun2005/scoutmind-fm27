"""Player identity resolution: save-local UID first, then auditable fallbacks.

A numeric UID alone is not a durable identity: FM reuses IDs of deleted created people, and separate saves can
number the same person differently. Resolution therefore records which strategy matched and how confident it is.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import IdentityConflict, IdentityMatch, Player, PlayerInstance
from ..localization import resolve_player_name_info
from ..utils import normalize_name, utcnow
from .protocol import PlayerRecord


@dataclass(frozen=True)
class ResolvedInstance:
    """Result of matching one incoming player row to a save-local instance."""

    instance: PlayerInstance
    created_instance: bool
    created_player: bool
    strategy: str
    confidence: float
    note: str | None = None


def _new_player(record: PlayerRecord) -> Player:
    return Player(
        full_name=record.name.strip(),
        normalized_name=normalize_name(record.name),
        birth_date=record.birth_date,
        nationality=record.nationality,
    )


def _contains_cjk(value: str) -> bool:
    return any("\u3400" <= ch <= "\u9fff" for ch in value)


def _refresh_player_name(player: Player, record: PlayerRecord) -> None:
    """把姓名作为可更新展示属性落库；身份仍以 UID 为准，姓名变化不改写 full_name。

    中文名只能来自游戏自身数据：离线官方词典，或读取器直接读到的游戏内中文姓名。
    没有可靠中文名时保留 NULL 并记录状态，绝不生成翻译。
    """
    info = resolve_player_name_info(record.name)
    zh = info["name_zh"]
    source = record.name_source
    status = record.name_status
    if not zh and (status == "VERIFIED_CHINESE_NAME" or _contains_cjk(record.name)):
        zh = record.name
        source = source or "game_memory_name"

    if zh:
        if not player.name_zh:
            player.name_zh = zh
        player.name_status = "VERIFIED_CHINESE_NAME"
        if not player.name_source:
            player.name_source = info["name_source"] or source
        return

    if not player.name_status:
        player.name_status = status or "VERIFIED_ORIGINAL_NAME"
    if not player.name_source:
        player.name_source = source or "game_memory_name"


def _record_match(session: Session, save_id: int, player: Player, strategy: str, confidence: float, **evidence: object) -> None:
    session.add(
        IdentityMatch(
            player_id=player.id,
            fm_save_id=save_id,
            strategy=strategy,
            confidence=confidence,
            evidence_json=_dumps(evidence),
        )
    )


def _dumps(value: dict[str, object]) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, default=str)


class NameBirthLookup:
    """一次导入内的 ``(归一化姓名, 生日) -> Player`` 缓存。

    “UID 查不到时按姓名+生日回退”的查询原本会对每个球员执行一次，且每次都扫描当前存档
    已累积的实例；首次导入 59k 人时因此退化为 O(n²)。这里用一次性预载的字典替代逐行查询，
    匹配条件（同存档、同名、同生日）保持不变。
    """

    __slots__ = ("_session", "_save_id", "_map")

    def __init__(self, session: Session, save_id: int) -> None:
        self._session = session
        self._save_id = save_id
        self._map: dict[tuple[str, object], Player] | None = None

    def _load(self) -> dict[tuple[str, object], Player]:
        rows = self._session.execute(
            select(Player)
            .join(PlayerInstance, PlayerInstance.player_id == Player.id)
            .where(PlayerInstance.fm_save_id == self._save_id)
        ).scalars()
        mapping: dict[tuple[str, object], Player] = {}
        for player in rows:
            mapping.setdefault((player.normalized_name, player.birth_date), player)
        return mapping

    def find(self, normalized_name: str, birth_date: object) -> Player | None:
        if self._map is None:
            self._map = self._load()
        return self._map.get((normalized_name, birth_date))

    def remember(self, player: Player) -> None:
        if self._map is not None:
            self._map.setdefault((player.normalized_name, player.birth_date), player)


def resolve_player_instance(
    session: Session,
    save_id: int,
    record: PlayerRecord,
    warnings: list[str],
    lookup: NameBirthLookup | None = None,
) -> ResolvedInstance:
    resolved = _resolve_player_instance(session, save_id, record, warnings, lookup)
    _refresh_player_name(resolved.instance.player, record)
    if lookup is not None:
        lookup.remember(resolved.instance.player)
    return resolved


def _resolve_player_instance(
    session: Session,
    save_id: int,
    record: PlayerRecord,
    warnings: list[str],
    lookup: NameBirthLookup | None = None,
) -> ResolvedInstance:
    """Find or create the instance for one player row and refresh its mutable links.

    UID reuse is detected by a birth-date mismatch on the same UID; the row then becomes a new instance with an
    incremented ``uid_occurrence`` instead of silently overwriting the previous identity.
    """
    base = session.scalar(
        select(PlayerInstance).where(
            PlayerInstance.fm_save_id == save_id,
            PlayerInstance.save_local_uid == record.save_local_uid,
            PlayerInstance.uid_occurrence == 0,
        )
    )
    if base is not None:
        player = base.player
        # 缺出生日期时不能"凭 UID 就合并"：同名才认为是同一人，异名则保留为冲突。
        if record.birth_date is None and normalize_name(record.name) != player.normalized_name:
            occurrence = (
                session.scalar(
                    select(func.max(PlayerInstance.uid_occurrence)).where(
                        PlayerInstance.fm_save_id == save_id,
                        PlayerInstance.save_local_uid == record.save_local_uid,
                    )
                )
                or 0
            ) + 1
            incoming = _new_player(record)
            session.add(incoming)
            session.flush()
            instance = PlayerInstance(
                player_id=incoming.id,
                fm_save_id=save_id,
                save_local_uid=record.save_local_uid,
                uid_occurrence=occurrence,
                game_unique_id=record.game_unique_id,
                club_id=None,
                position=record.position,
                last_seen_at=utcnow(),
            )
            session.add(instance)
            session.flush()
            warnings.append(
                f"球员 UID {record.save_local_uid} 缺少出生日期且姓名与既有身份不同（{player.full_name} ≠ {record.name}），"
                "已保留为两个身份并记录冲突，未做合并"
            )
            _record_conflict(
                session,
                save_id,
                record,
                existing=player,
                incoming=incoming,
                reason="missing_birth_date_name_mismatch",
                resolution="kept_both",
            )
            _record_match(
                session,
                save_id,
                incoming,
                "uid_reuse_missing_birthdate",
                0.4,
                uid=record.save_local_uid,
                occurrence=occurrence,
                name=record.name,
                existing_name=player.full_name,
            )
            return ResolvedInstance(instance, True, True, "uid_reuse_missing_birthdate", 0.4, "缺出生日期的 UID 复用")

        if record.birth_date and player.birth_date and record.birth_date != player.birth_date:
            # 这个 UID 可能已经被复用：先找"姓名 + 生日都吻合"的既有 occurrence，而不是再新建一个。
            existing_occurrence = session.scalar(
                select(PlayerInstance)
                .join(Player, Player.id == PlayerInstance.player_id)
                .where(
                    PlayerInstance.fm_save_id == save_id,
                    PlayerInstance.save_local_uid == record.save_local_uid,
                    Player.normalized_name == normalize_name(record.name),
                    Player.birth_date == record.birth_date,
                )
                .limit(1)
            )
            # 同名 + 同 UID + 生日只差不到一年：几乎总是数据源精度差异（按年龄/年积日推导的生日 vs 精确生日），
            # 不是 UID 复用。按同一身份处理，并用新观测修正生日，避免制造重复身份。
            near_match = (
                normalize_name(record.name) == player.normalized_name
                and player.birth_date is not None
                and abs((record.birth_date - player.birth_date).days) <= 366
            )
            if near_match:
                old_birth_date = player.birth_date
                player.birth_date = record.birth_date
                resolve_open_conflicts(session, save_id, record.save_local_uid, player.id, resolution="birth_date_precision")
                _record_match(
                    session,
                    save_id,
                    player,
                    "uid_name_dob_drift",
                    0.8,
                    uid=record.save_local_uid,
                    name=record.name,
                    previous_birth_date=old_birth_date,
                    new_birth_date=record.birth_date,
                    days=abs((record.birth_date - old_birth_date).days),
                )
                _refresh_instance(base, record)
                return ResolvedInstance(base, False, False, "uid_name_dob_drift", 0.8, "生日精度差异")

            if existing_occurrence is not None:
                resolve_open_conflicts(session, save_id, record.save_local_uid, existing_occurrence.player_id)
                _record_match(
                    session,
                    save_id,
                    existing_occurrence.player,
                    "uid_occurrence_match",
                    0.95,
                    uid=record.save_local_uid,
                    occurrence=existing_occurrence.uid_occurrence,
                    name=record.name,
                    birth_date=record.birth_date,
                )
                _refresh_instance(existing_occurrence, record)
                return ResolvedInstance(existing_occurrence, False, False, "uid_occurrence_match", 0.95)

            occurrence = (
                session.scalar(
                    select(func.max(PlayerInstance.uid_occurrence)).where(
                        PlayerInstance.fm_save_id == save_id,
                        PlayerInstance.save_local_uid == record.save_local_uid,
                    )
                )
                or 0
            ) + 1
            player = _new_player(record)
            session.add(player)
            session.flush()
            instance = PlayerInstance(
                player_id=player.id,
                fm_save_id=save_id,
                save_local_uid=record.save_local_uid,
                uid_occurrence=occurrence,
                game_unique_id=record.game_unique_id,
                club_id=None,
                position=record.position,
                last_seen_at=utcnow(),
            )
            session.add(instance)
            session.flush()
            warnings.append(
                f"球员 UID {record.save_local_uid} 的出生日期与既有身份不一致，已按 ID 复用处理并新建实例"
            )
            _record_conflict(
                session,
                save_id,
                record,
                existing=base.player,
                incoming=player,
                reason="birth_date_mismatch",
                resolution="uid_occurrence",
                fields="birth_date",
                confidence=0.9,
            )
            _record_match(
                session,
                save_id,
                player,
                "uid_reuse_new_identity",
                0.9,
                uid=record.save_local_uid,
                occurrence=occurrence,
                birth_date=record.birth_date,
            )
            return ResolvedInstance(instance, True, True, "uid_reuse_new_identity", 0.9, "UID 复用")

        same_name = normalize_name(record.name) == player.normalized_name

        # 第二次导入补上了出生日期、但姓名不同：不能因为"现在有生日了"就把新记录合并进旧身份。
        # 旧身份从未证明过生日，补上的生日只属于新记录。
        if player.birth_date is None and record.birth_date is not None and not same_name:
            occurrence = (
                session.scalar(
                    select(func.max(PlayerInstance.uid_occurrence)).where(
                        PlayerInstance.fm_save_id == save_id,
                        PlayerInstance.save_local_uid == record.save_local_uid,
                    )
                )
                or 0
            ) + 1
            incoming = _new_player(record)
            session.add(incoming)
            session.flush()
            instance = PlayerInstance(
                player_id=incoming.id,
                fm_save_id=save_id,
                save_local_uid=record.save_local_uid,
                uid_occurrence=occurrence,
                game_unique_id=record.game_unique_id,
                club_id=None,
                position=record.position,
                last_seen_at=utcnow(),
            )
            session.add(instance)
            session.flush()
            warnings.append(
                f"球员 UID {record.save_local_uid} 的既有身份没有出生日期，新记录带来了生日但姓名不同"
                f"（{player.full_name} ≠ {record.name}）；已保留两个身份并记录冲突，未把生日写进旧身份"
            )
            _record_conflict(
                session,
                save_id,
                record,
                existing=player,
                incoming=incoming,
                reason="birth_date_added_name_mismatch",
                resolution="kept_both",
                fields="name,birth_date",
            )
            _record_match(
                session,
                save_id,
                incoming,
                "uid_new_identity_with_birthdate",
                0.5,
                uid=record.save_local_uid,
                occurrence=occurrence,
                name=record.name,
                existing_name=player.full_name,
            )
            return ResolvedInstance(instance, True, True, "uid_new_identity_with_birthdate", 0.5, "补生日但异名")

        if player.birth_date is None and record.birth_date is not None and same_name:
            player.birth_date = record.birth_date
            _record_match(
                session,
                save_id,
                player,
                "uid_birthdate_fill",
                0.9,
                uid=record.save_local_uid,
                birth_date=record.birth_date,
                name=record.name,
            )
        elif player.birth_date is not None and record.birth_date == player.birth_date and not same_name:
            # 改名：UID 与生日一致，只有姓名变了。这是真实情况，不是冲突。
            _record_match(
                session,
                save_id,
                player,
                "uid_rename",
                0.85,
                uid=record.save_local_uid,
                previous_name=player.full_name,
                new_name=record.name,
                birth_date=record.birth_date,
            )
            warnings.append(f"球员 UID {record.save_local_uid} 姓名由「{player.full_name}」变为「{record.name}」，按改名处理，身份不变")

        if player.nationality is None and record.nationality is not None:
            player.nationality = record.nationality
        if player.birth_date is not None and record.birth_date == player.birth_date and not same_name:
            # 身份沿用旧记录；姓名只作为证据保留，不覆盖稳定身份里的姓名。
            pass
        resolve_open_conflicts(session, save_id, record.save_local_uid, player.id, resolution="later_evidence")
        _refresh_instance(base, record)
        return ResolvedInstance(base, False, False, "save_local_uid", 1.0)

    player: Player | None = None
    if record.birth_date is not None:
        if lookup is not None:
            player = lookup.find(normalize_name(record.name), record.birth_date)
        else:
            player = session.scalar(
                select(Player)
                .join(PlayerInstance, PlayerInstance.player_id == Player.id)
                .where(
                    PlayerInstance.fm_save_id == save_id,
                    Player.normalized_name == normalize_name(record.name),
                    Player.birth_date == record.birth_date,
                )
                .limit(1)
            )

    if player is not None:
        instance = PlayerInstance(
            player_id=player.id,
            fm_save_id=save_id,
            save_local_uid=record.save_local_uid,
            uid_occurrence=0,
            game_unique_id=record.game_unique_id,
            club_id=None,
            position=record.position,
            last_seen_at=utcnow(),
        )
        session.add(instance)
        session.flush()
        _refresh_instance(instance, record)
        _record_match(
            session,
            save_id,
            player,
            "name_birthdate",
            0.8,
            name=record.name,
            birth_date=record.birth_date,
            uid=record.save_local_uid,
        )
        return ResolvedInstance(instance, True, False, "name_birthdate", 0.8)

    player = _new_player(record)
    session.add(player)
    session.flush()
    instance = PlayerInstance(
        player_id=player.id,
        fm_save_id=save_id,
        save_local_uid=record.save_local_uid,
        uid_occurrence=0,
        game_unique_id=record.game_unique_id,
        club_id=None,
        position=record.position,
        last_seen_at=utcnow(),
    )
    session.add(instance)
    session.flush()
    confidence = 1.0 if record.birth_date is not None else 0.6
    _record_match(
        session,
        save_id,
        player,
        "new_identity",
        confidence,
        name=record.name,
        birth_date=record.birth_date,
        uid=record.save_local_uid,
    )
    return ResolvedInstance(instance, True, True, "new_identity", confidence)


def _record_conflict(
    session: Session,
    save_id: int,
    record: PlayerRecord,
    *,
    existing: Player,
    incoming: Player,
    reason: str,
    resolution: str,
    fields: str | None = None,
    confidence: float | None = None,
) -> None:
    """Persist one identity conflict with both sides of the evidence."""
    session.add(
        IdentityConflict(
            fm_save_id=save_id,
            save_local_uid=record.save_local_uid,
            reason=reason,
            existing_player_id=existing.id,
            incoming_player_id=incoming.id,
            existing_name=existing.full_name,
            incoming_name=record.name,
            existing_birth_date=existing.birth_date,
            incoming_birth_date=record.birth_date,
            resolution=resolution,
            status="open",
            conflict_fields=fields,
            confidence=confidence,
            source_scan_id=None,
            evidence_json=_dumps(
                {
                    "uid": record.save_local_uid,
                    "reason": reason,
                    "existing_player_id": existing.id,
                    "incoming_player_id": incoming.id,
                }
            ),
        )
    )


def resolve_open_conflicts(
    session: Session,
    save_id: int,
    save_local_uid: str,
    player_id: int,
    *,
    resolution: str = "later_evidence",
) -> int:
    """Close open conflicts for this UID once a later record matches one side unambiguously.

    Returns the number of conflicts closed. The chosen identity keeps its id; the other side stays
    as a separate identity, so closing a conflict never merges data.
    """
    conflicts = session.scalars(
        select(IdentityConflict).where(
            IdentityConflict.fm_save_id == save_id,
            IdentityConflict.save_local_uid == save_local_uid,
            IdentityConflict.status == "open",
        )
    ).all()
    closed = 0
    for conflict in conflicts:
        if player_id not in {conflict.existing_player_id, conflict.incoming_player_id}:
            continue
        conflict.status = "resolved"
        conflict.resolution = resolution
        conflict.resolved_at = utcnow()
        closed += 1
    return closed


def _refresh_instance(instance: PlayerInstance, record: PlayerRecord) -> None:
    instance.last_seen_at = utcnow()
    if record.game_unique_id:
        instance.game_unique_id = record.game_unique_id
    if record.position:
        instance.position = record.position
