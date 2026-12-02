"""原始对象引用关系图（只读）。

交易记录不是独立表：它通过 ``person_selector`` 与 ``team_id`` 引用球员和俱乐部。
本模块把已解析行组织成可复核的三元关系，并统计重复与断链，供账本去重使用。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

from .transfer_record_discovery import RawTransferRow


@dataclass
class ReferenceGraph:
    nodes: Counter = field(default_factory=Counter)
    edges: dict[str, int] = field(default_factory=dict)
    duplicate_keys: dict[str, int] = field(default_factory=dict)
    unresolved_players: int = 0
    unresolved_clubs: int = 0

    def to_dict(self) -> dict[str, object]:
        return {
            "nodes": dict(self.nodes),
            "edge_types": dict(self.edges),
            "duplicate_keys": dict(
                sorted(self.duplicate_keys.items(), key=lambda item: -item[1])[:20]
            ),
            "duplicate_groups": sum(1 for v in self.duplicate_keys.values() if v > 1),
            "unresolved_players": self.unresolved_players,
            "unresolved_clubs": self.unresolved_clubs,
        }


def build_reference_graph(
    rows: list[RawTransferRow],
    *,
    player_uid_for_selector: Callable[[int], str | None],
    club_uid_for_team: Callable[[int], str | None],
) -> ReferenceGraph:
    graph = ReferenceGraph()
    fingerprints: Counter = Counter()
    for row in rows:
        if not row.fields_available:
            continue
        player_uid = None
        if row.person_selector is not None:
            player_uid = player_uid_for_selector(row.person_selector)
            if player_uid is None:
                graph.unresolved_players += 1
        buyer_uid = club_uid_for_team(row.buyer_team_id) if row.buyer_team_id else None
        seller_uid = club_uid_for_team(row.seller_team_id) if row.seller_team_id else None
        if row.buyer_team_id and buyer_uid is None:
            graph.unresolved_clubs += 1
        if row.seller_team_id and seller_uid is None and row.seller_team_id != 0xFFFFFFFF:
            graph.unresolved_clubs += 1
        if player_uid:
            graph.nodes["player"] += 1
            graph.edges["player->transfer"] = graph.edges.get("player->transfer", 0) + 1
        if buyer_uid:
            graph.nodes["buyer_club"] += 1
        if seller_uid:
            graph.nodes["seller_club"] += 1
        fingerprint = "|".join(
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
        fingerprints[fingerprint] += 1
    graph.duplicate_keys = {key: count for key, count in fingerprints.items() if count > 1}
    return graph
