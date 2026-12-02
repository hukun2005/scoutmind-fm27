"""字段语义验证：用真实数据统计确认状态码/类型码含义。

验证方法（不使用游戏页面、不猜测）：

1. 对每条已解析行，解析球员当前俱乐部与买方/卖方俱乐部；
2. 若某状态码代表“已完成转会”，则球员当前俱乐部应高比例等于买方；
3. 若代表“未完成/取消”，则球员不应在买方，且日期分布不同；
4. 输出每个 (kind, status) 的一致率，作为语义分级证据。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from .constants import kind_label, status_semantics
from .transfer_record_discovery import RawTransferRow


@dataclass
class StatusEvidence:
    kind: int
    status_code: int
    total: int = 0
    player_in_buyer_club: int = 0
    dated_in_past: int = 0
    dated_in_future: int = 0
    positive_fee: int = 0
    seller_missing: int = 0
    samples: list[dict[str, object]] = field(default_factory=list)

    @property
    def club_match_rate(self) -> float:
        return round(self.player_in_buyer_club / self.total, 4) if self.total else 0.0


@dataclass
class SemanticsValidation:
    rows_checked: int
    by_kind_status: dict[str, dict[str, object]]
    conclusions: dict[str, dict[str, object]]

    def to_dict(self) -> dict[str, object]:
        return {
            "rows_checked": self.rows_checked,
            "by_kind_status": self.by_kind_status,
            "conclusions": self.conclusions,
        }


MISSING_REFERENCE = 0xFFFFFFFF


def validate_status_semantics(
    rows: list[RawTransferRow],
    *,
    player_club_uid: Callable[[int], str | None],
    club_uid_for_team: Callable[[int], str | None],
    game_date: date | None,
    sample_limit: int = 4,
) -> SemanticsValidation:
    """统计每个 (kind, status) 的一致率，并给出分级结论。"""

    evidence: dict[tuple[int, int], StatusEvidence] = {}
    checked = 0
    for row in rows:
        if not row.fields_available or row.status_code is None:
            continue
        checked += 1
        key = (row.kind, row.status_code)
        item = evidence.setdefault(key, StatusEvidence(row.kind, row.status_code))
        item.total += 1
        buyer_uid = club_uid_for_team(row.buyer_team_id) if row.buyer_team_id else None
        current_club = player_club_uid(row.person_selector) if row.person_selector else None
        if buyer_uid is not None and current_club == buyer_uid:
            item.player_in_buyer_club += 1
        if row.transfer_date is not None and game_date is not None:
            if row.transfer_date <= game_date:
                item.dated_in_past += 1
            else:
                item.dated_in_future += 1
        if row.fee_raw and row.fee_raw > 0:
            item.positive_fee += 1
        if row.seller_team_id in (0, MISSING_REFERENCE):
            item.seller_missing += 1
        if len(item.samples) < sample_limit:
            item.samples.append(
                {
                    "ordinal": row.ordinal,
                    "person_selector": row.person_selector,
                    "player_current_club_uid": current_club,
                    "buyer_club_uid": buyer_uid,
                    "seller_team_id": row.seller_team_id,
                    "fee_raw": row.fee_raw,
                    "transfer_date": str(row.transfer_date) if row.transfer_date else None,
                }
            )

    by_kind_status: dict[str, dict[str, object]] = {}
    conclusions: dict[str, dict[str, object]] = {}
    for (kind, code), item in sorted(evidence.items()):
        key = f"{kind_label(kind)}:{code}"
        by_kind_status[key] = {
            "total": item.total,
            "player_in_buyer_club": item.player_in_buyer_club,
            "club_match_rate": item.club_match_rate,
            "dated_in_past": item.dated_in_past,
            "dated_in_future": item.dated_in_future,
            "positive_fee": item.positive_fee,
            "seller_missing": item.seller_missing,
            "samples": item.samples,
        }
        semantics = status_semantics(code)
        conclusions[key] = {
            "status": semantics.status,
            "verification": semantics.verification,
            "evidence": semantics.evidence,
            "observed_club_match_rate": item.club_match_rate,
            "observed_total": item.total,
        }
    return SemanticsValidation(
        rows_checked=checked,
        by_kind_status=by_kind_status,
        conclusions=conclusions,
    )
