"""V4.5.3 数据源能力实测探针（只读）。

用途：在**真实 FM27 存档快照**上核实 V4.5.3 能力矩阵所需的最小事实集合：

* 全球俱乐部目录规模（俱乐部表）；
* 全球球员/合同链规模；
* ``transfer_offers`` / ``loan_offers`` 的真实覆盖范围（是否只涉及执教俱乐部）；
* 合同链中“最近转会窗口内的俱乐部变更”规模（只能算 OBSERVED_FACT 候选，不是已完成转会）；
* 所有未知字段保持 NULL，不推断金额与交易类型。

脚本只读取安全快照，不打开正在写入的源存档，不修改任何文件。

用法（仓库根目录）：

    backend\\.venv\\Scripts\\python.exe scripts\\v453_capability_probe.py [--save <path>]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.save_discovery import SaveDiscoveryService  # noqa: E402
from app.services.save_snapshot import SaveSnapshotService  # noqa: E402

DEFAULT_DEST = REPO_ROOT / "artifacts" / "v4.5.3" / "real-save"


def _log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _coded(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    return {
        "label": getattr(getattr(value, "label", None), "name", None),
        "raw": getattr(value, "raw", None),
        "text": str(value),
    }


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, set):
        return sorted(value)
    if hasattr(value, "name"):
        return value.name
    return str(value)


def probe(snapshot_path: Path) -> dict[str, Any]:
    import fmsave

    _log(f"fmsave {fmsave.__version__}；打开快照……")
    save = fmsave.open(str(snapshot_path), strict=False)
    try:
        info = save.info
        game_date = _as_date(getattr(info, "game_date", None))

        _log("读取俱乐部表……")
        club_uids: set[int] = set()
        club_rows = 0
        for club in save.clubs():
            club_rows += 1
            uid = getattr(club, "uid", None)
            if uid is not None:
                club_uids.add(int(uid))

        _log("读取主教练俱乐部……")
        managed_club_uids: set[int] = set()
        managed: list[dict[str, Any]] = []
        for item in save.managed_clubs():
            uid = getattr(item, "club_uid", None)
            if uid is not None:
                managed_club_uids.add(int(uid))
            managed.append(
                {
                    "club_uid": int(uid) if uid is not None else None,
                    "club_name": getattr(item, "club_name", None),
                }
            )

        _log("读取球员表……")
        player_rows = 0
        for _ in save.players():
            player_rows += 1

        _log("读取转会报价 / 租借报价 / 转会窗口……")
        offers: list[dict[str, Any]] = []
        for offer in save.transfer_offers():
            buyer_uid = getattr(offer, "buyer_club_uid", None)
            seller_uid = getattr(offer, "seller_club_uid", None)
            offers.append(
                {
                    "id": getattr(offer, "id", None),
                    "player_uid": getattr(offer, "player_uid", None),
                    "player_name": getattr(offer, "player_name", None),
                    "buyer_club_uid": int(buyer_uid) if buyer_uid is not None else None,
                    "seller_club_uid": int(seller_uid) if seller_uid is not None else None,
                    "buyer_is_managed": buyer_uid in managed_club_uids if buyer_uid is not None else False,
                    "seller_is_managed": seller_uid in managed_club_uids if seller_uid is not None else False,
                    "fee": getattr(offer, "fee", None),
                    "submitted_on": _as_date(getattr(offer, "submitted_on", None)),
                    "transfer_date": _as_date(getattr(offer, "transfer_date", None)),
                    "status": _coded(getattr(offer, "status", None)),
                    "has_installments": bool(getattr(offer, "installment_fees", ()) or ()),
                    "has_appearance_fees": bool(getattr(offer, "appearance_fees", ()) or ()),
                    "next_sale_profit_percent": getattr(offer, "next_sale_profit_percent", None),
                }
            )
        loan_rows = 0
        for _ in save.loan_offers():
            loan_rows += 1
        window_rows = 0
        for _ in save.transfer_windows():
            window_rows += 1

        _log("读取合同表并统计合同链（约 1-2 分钟）……")
        contract_rows = 0
        chain_records = 0
        chain_club_uids: set[int] = set()
        players_with_chain = 0
        recent_window_days = 400
        cutoff = None
        if game_date is not None:
            cutoff = date.fromordinal(game_date.toordinal() - recent_window_days)
        recent_changes = 0
        recent_change_players = 0
        recent_change_clubs: set[int] = set()
        chain_club_change_records = 0
        for contract in save.contracts():
            contract_rows += 1
            chain = tuple(getattr(contract, "chain", ()) or ())
            if not chain:
                continue
            players_with_chain += 1
            chain_records += len(chain)
            previous_club: int | None = None
            player_recent = False
            for record in chain:
                uid = getattr(record, "club_uid", None)
                uid_int = int(uid) if uid is not None else None
                if uid_int is not None:
                    chain_club_uids.add(uid_int)
                start = _as_date(getattr(record, "start", None))
                if previous_club is not None and uid_int is not None and uid_int != previous_club:
                    chain_club_change_records += 1
                    if cutoff is not None and start is not None and cutoff <= start <= game_date:
                        recent_changes += 1
                        recent_change_clubs.add(uid_int)
                        player_recent = True
                if uid_int is not None:
                    previous_club = uid_int
            if player_recent:
                recent_change_players += 1

        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "fmsave_version": fmsave.__version__,
            "game": getattr(info, "game", None),
            "build": getattr(info, "build", None),
            "known_build": getattr(info, "known_build", None),
            "game_date": game_date.isoformat() if game_date else None,
            "save_name_present": bool(getattr(info, "save_name", None)),
            "counts": {
                "clubs": club_rows,
                "players": player_rows,
                "contracts": contract_rows,
                "players_with_chain": players_with_chain,
                "chain_records": chain_records,
                "transfer_offers": len(offers),
                "loan_offers": loan_rows,
                "transfer_windows": window_rows,
            },
            "transfer_offer_scope": {
                "managed_club_uids": sorted(managed_club_uids),
                "offers_total": len(offers),
                "offers_with_non_managed_party": sum(
                    1
                    for offer in offers
                    if not offer["buyer_is_managed"] and not offer["seller_is_managed"]
                ),
                "offers_all": offers[:50],
            },
            "contract_chain_proxy": {
                "note": (
                    "合同链中的俱乐部变更只能作为 OBSERVED_FACT 注册变更候选，"
                    "不是已完成转会：没有交易类型、没有转会费、没有独立交易证据。"
                ),
                "distinct_clubs_in_chains": len(chain_club_uids),
                "chain_club_change_records": chain_club_change_records,
                "recent_window_days": recent_window_days,
                "recent_club_change_records": recent_changes,
                "recent_club_change_players": recent_change_players,
                "recent_destination_clubs": len(recent_change_clubs),
            },
            "honesty": {
                "real_data": True,
                "synthetic_data": False,
                "fees_for_chain_changes": "UNKNOWN",
                "completed_transfer_evidence": "NONE",
            },
        }
    finally:
        try:
            save.close()
        except Exception:  # noqa: BLE001
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description="V4.5.3 data source capability probe")
    parser.add_argument("--save", help="显式指定存档路径")
    parser.add_argument("--out", default=str(DEFAULT_DEST / "capability_probe.json"))
    args = parser.parse_args()

    discovery = SaveDiscoveryService(include_content_hash=False, probe_metadata=True).discover()
    candidate = None
    if args.save:
        target = Path(args.save).resolve()
        candidate = next((c for c in discovery.candidates if c.path.resolve() == target), None)
        if candidate is None:
            raise SystemExit("显式指定的存档不在发现列表中，拒绝读取。")
    else:
        candidate = discovery.most_likely
        if candidate is None:
            raise SystemExit("没有发现可用存档。")

    snapshot = SaveSnapshotService(DEFAULT_DEST / "snapshots", stability_seconds=2.0, max_attempts=4).create_snapshot(
        candidate.path, reason="v4.5.3-capability-probe"
    )
    if not snapshot.verified:
        raise SystemExit("快照未通过一致性校验，拒绝读取。")

    result = probe(Path(snapshot.snapshot_path))
    result["snapshot"] = {
        "sha256": snapshot.sha256,
        "size_bytes": snapshot.size_bytes,
        "verified": snapshot.verified,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")
    _log(f"证据 JSON：{out}")
    _log(f"计数：{result['counts']}")
    _log(f"报价范围：{result['transfer_offer_scope']}")
    _log(f"合同链代理：{result['contract_chain_proxy']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
