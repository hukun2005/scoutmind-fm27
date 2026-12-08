"""V6.6.14：转会列表按球员姓名搜索。"""

from __future__ import annotations

from tests.helpers import import_document, player_row, scan_document, transfer_row


def test_transfers_search_filters_by_player_name(client, db, save):
    players = [player_row("P1", "Kane Harry"), player_row("P2", "Saka Bukayo")]
    transfers = [
        transfer_row("T1", "P1", "Kane Harry", fee=1_000_000, when="2026-07-01"),
        transfer_row("T2", "P2", "Saka Bukayo", fee=2_000_000, when="2026-07-02"),
    ]
    import_document(db, scan_document(players=players, transfers=transfers))
    body = client.get(f"/api/v1/transfers?save_id={save.id}&search=Kane").json()
    assert body["total"] == 1
    assert body["items"][0]["player_name"] == "Kane Harry"
