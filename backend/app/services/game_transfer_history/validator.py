"""证据校验、身份匹配与置信度升级。

规则：

* 只凭姓名不得直接合并球员；同名多个实例保持歧义并降级；
* 俱乐部名必须能在当前存档中找到唯一匹配，否则保持候选；
* ``HIGH`` 才允许进入“已验证交易事实库”，``MEDIUM`` 进入候选库；
* 未知金额保持 ``None``。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models import Club, Player, PlayerInstance
from .models import Confidence, ParsedTransferRow, VerificationStatus


def normalize_display_name(value: str) -> str:
    """保留中日韩字符的姓名归一化（``utils.normalize_name`` 只保留拉丁字母）。"""

    decomposed = unicodedata.normalize("NFKC", value or "")
    lowered = decomposed.lower()
    return re.sub(r"[\s'’·.,，．\-_()（）]", "", lowered)


@dataclass
class IdentityMatch:
    uid: str | None
    canonical_name: str | None
    matches: int
    ambiguous: bool = False


@dataclass
class PageValidation:
    total_rows: int
    verified: int
    partial: int
    low: int
    rejected: int
    notes: list[str] = field(default_factory=list)

    @property
    def acceptable(self) -> bool:
        # 至少有可校验的数据行，且不是全部低置信。
        return self.total_rows > 0 and (self.verified + self.partial) > 0

    def to_dict(self) -> dict[str, object]:
        return {
            "total_rows": self.total_rows,
            "verified": self.verified,
            "partial": self.partial,
            "low": self.low,
            "rejected": self.rejected,
            "acceptable": self.acceptable,
            "notes": list(self.notes),
        }


def match_club(db: Session, save_id: int, name: str | None) -> IdentityMatch:
    if not name:
        return IdentityMatch(None, None, 0)
    normalized = normalize_display_name(name)
    rows = db.execute(
        select(Club.uid, Club.name)
        .where(
            Club.fm_save_id == save_id,
            (func.lower(Club.name) == name.lower()) | (Club.normalized_name == normalized),
        )
        .limit(5)
    ).all()
    if not rows:
        return IdentityMatch(None, name, 0)
    if len(rows) > 1:
        return IdentityMatch(rows[0][0], rows[0][1], len(rows), ambiguous=True)
    return IdentityMatch(rows[0][0], rows[0][1], 1)


def match_player(db: Session, save_id: int, name: str | None) -> IdentityMatch:
    if not name:
        return IdentityMatch(None, None, 0)
    normalized = normalize_display_name(name)
    statement = (
        select(PlayerInstance.save_local_uid, Player.full_name)
        .join(Player, Player.id == PlayerInstance.player_id)
        .where(
            PlayerInstance.fm_save_id == save_id,
            (func.lower(Player.full_name) == name.lower())
            | (Player.normalized_name == normalized)
            | (func.lower(Player.name_zh) == name.lower()),
        )
        .limit(5)
    )
    rows = db.execute(statement).all()
    if not rows:
        return IdentityMatch(None, name, 0)
    if len(rows) > 1:
        return IdentityMatch(rows[0][0], rows[0][1], len(rows), ambiguous=True)
    return IdentityMatch(rows[0][0], rows[0][1], 1)


def attach_identity(db: Session, save_id: int, rows: Iterable[ParsedTransferRow]) -> None:
    for row in rows:
        player = match_player(db, save_id, row.player_name)
        row.player_uid = player.uid
        from_club = match_club(db, save_id, row.from_club_name)
        to_club = match_club(db, save_id, row.to_club_name)
        row.from_club_uid = from_club.uid
        row.to_club_uid = to_club.uid

        ambiguous = player.ambiguous or from_club.ambiguous or to_club.ambiguous
        row.identity_ambiguous = ambiguous
        if ambiguous:
            if row.verification_status == VerificationStatus.VERIFIED.value:
                row.verification_status = VerificationStatus.PARTIALLY_VERIFIED.value
                row.confidence = Confidence.MEDIUM.value
            row.reasons.append("身份存在多个同名候选，保留待人工确认")
        elif player.matches == 0:
            row.reasons.append("球员姓名未在存档唯一匹配")
        if from_club.matches == 0:
            row.reasons.append("转出俱乐部未在存档匹配")
        if to_club.matches == 0:
            row.reasons.append("转入俱乐部未在存档匹配")


def validate_rows(rows: Iterable[ParsedTransferRow]) -> PageValidation:
    """纯字段校验（不依赖数据库），用于页面级验收。"""

    total = verified = partial = low = rejected = 0
    notes: list[str] = []
    for row in rows:
        total += 1
        if row.verification_status == VerificationStatus.VERIFIED.value:
            verified += 1
        elif row.verification_status == VerificationStatus.PARTIALLY_VERIFIED.value:
            partial += 1
        elif row.verification_status == VerificationStatus.REJECTED.value:
            rejected += 1
        else:
            low += 1
        if row.identity_ambiguous:
            notes.append(f"{row.player_name or '未知球员'}：身份歧义")
    return PageValidation(total, verified, partial, low, rejected, notes)


def reject_unverifiable(row: ParsedTransferRow, reason: str) -> None:
    row.verification_status = VerificationStatus.REJECTED.value
    row.confidence = Confidence.REJECTED.value
    row.reasons.append(reason)


__all__ = [
    "IdentityMatch",
    "PageValidation",
    "attach_identity",
    "match_club",
    "match_player",
    "reject_unverifiable",
    "validate_rows",
]
