"""V6.6.9：市场学习状态必须说明数据来源赛季。"""

from __future__ import annotations


def test_learning_status_reports_data_source(client, save):
    body = client.get(f"/api/v1/market/learning/status?save_id={save.id}").json()
    source = body["data_source"]
    assert source["scope"] in {"current_season", "latest_season", "unknown"}
    assert "label" in source and "description" in source
    isolated = body["isolated_samples"]
    assert isolated["source"] == "fm27_club_join"
    assert isolated["count"] >= 0
    if source["season"]:
        assert source["label"] == f"{source['season']} 赛季"
