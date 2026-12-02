"""去重与双边匹配。

去重键完全来自原始字段（球员 UID、买卖方 UID、日期、金额、行类型），
不使用姓名，避免同名球员被合并。
"""

from __future__ import annotations

import hashlib
from collections import defaultdict

from .extractor import LedgerRecord


def fingerprint(record: LedgerRecord) -> str:
    basis = "|".join(
        str(value)
        for value in (
            record.player_uid,
            record.buyer_club_uid or record.buyer_team_id,
            record.seller_club_uid or record.seller_team_id,
            record.transfer_date,
            record.fee_raw,
            record.record_kind,
        )
    )
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


def duplicate_groups(records: list[LedgerRecord]) -> dict[str, list[LedgerRecord]]:
    groups: dict[str, list[LedgerRecord]] = defaultdict(list)
    for record in records:
        groups[fingerprint(record)].append(record)
    return {key: rows for key, rows in groups.items() if len(rows) > 1}


def bilateral_groups(records: list[LedgerRecord]) -> dict[str, list[LedgerRecord]]:
    """同一球员、同一日期、互为买卖方的两行（买方视角/卖方视角）。"""

    groups: dict[str, list[LedgerRecord]] = defaultdict(list)
    for record in records:
        key = "|".join(
            str(value)
            for value in (
                record.player_uid,
                record.transfer_date,
                record.buyer_club_uid,
                record.seller_club_uid,
            )
        )
        groups[key].append(record)
    return {key: rows for key, rows in groups.items() if len(rows) > 1}
