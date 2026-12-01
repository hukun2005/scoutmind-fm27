"""V4.3.6 Phase 3：合同按字段读取、落库与展示。

规则：一个字段失败不得把整份合同判为无效；没有证据的字段必须显式 UNAVAILABLE。
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.ingestion.protocol import PlayerRecord
from app.models import PlayerInstance, PlayerSnapshot

from tests.helpers import import_document, player_row, scan_document


def _unavailable(reason: str) -> dict:
    return {"value": None, "status": "UNAVAILABLE", "source": "not_provided_by_reader", "reason": reason}


def _contract(end: str | None = "2029-06-30", wage: int | None = 40_000) -> dict:
    return {
        "end_date": {
            "value": end,
            "status": "VERIFIED" if end else "UNAVAILABLE",
            "source": "game_memory_person_expires",
            "reason": None if end else "upstream_dump_missing_contract_expiry",
        },
        "wage": {
            "value": wage,
            "status": "VERIFIED" if wage else "UNAVAILABLE",
            "source": "game_memory_person_wage",
            "reason": None if wage else "upstream_dump_missing_wage",
        },
        "wage_period": _unavailable("weekly_period_not_verified_against_ui"),
        "start_date": _unavailable("no_verified_contract_start_layout"),
        "contract_type": _unavailable("no_verified_contract_type_field"),
        "renewal_status": _unavailable("no_verified_renewal_status_field"),
        "release_clause": _unavailable("no_verified_release_clause_field"),
        "bonuses": _unavailable("upstream_dump_has_no_bonus_fields"),
        "state": _unavailable("status_flags_are_transfer_listing_not_contract_state"),
    }


def _import(db, players: list[dict]) -> None:
    import_document(db, scan_document(players=players))


def test_import_persists_per_field_contract_status(db):
    row = player_row("P1", "Bobby Thomas")
    row["contract"] = _contract()
    _import(db, [row])

    instance = db.query(PlayerInstance).one()
    snapshot = db.query(PlayerSnapshot).filter(PlayerSnapshot.player_instance_id == instance.id).one()
    assert snapshot.wage == 40_000
    assert snapshot.contract_end.isoformat() == "2029-06-30"

    stored = json.loads(snapshot.contract_fields_json)
    assert stored["end_date"]["status"] == "VERIFIED"
    assert stored["end_date"]["value"] == "2029-06-30"
    assert stored["wage"]["status"] == "VERIFIED"
    # 不可用字段不得被丢弃，必须保留状态与原因。
    assert stored["start_date"]["status"] == "UNAVAILABLE"
    assert stored["start_date"]["reason"] == "no_verified_contract_start_layout"
    assert stored["wage_period"]["value"] is None


def test_snapshot_without_contract_keeps_null(db):
    row = player_row("P1", "Bobby Thomas")
    _import(db, [row])

    snapshot = db.query(PlayerSnapshot).one()
    assert snapshot.contract_fields_json is None


def test_player_api_exposes_contract_fields(client, db, save):
    row = player_row("P1", "Bobby Thomas")
    row["contract"] = _contract()
    _import(db, [row])

    body = client.get(f"/api/v1/players?save_id={save.id}&limit=50").json()
    item = next(entry for entry in body["items"] if entry["name"] == "Bobby Thomas")
    fields = item["contract_fields"]
    assert fields["end_date"]["status"] == "VERIFIED"
    assert fields["wage"]["value"] == 40_000
    assert fields["release_clause"]["status"] == "UNAVAILABLE"
    assert fields["release_clause"]["value"] is None


def test_player_detail_exposes_contract_fields(client, db, save):
    row = player_row("P1", "Bobby Thomas")
    row["contract"] = _contract(end=None, wage=None)
    _import(db, [row])

    instance = db.query(PlayerInstance).one()
    body = client.get(f"/api/v1/players/{instance.id}").json()
    fields = body["summary"]["contract_fields"]
    # 两个字段都不可用时仍返回完整对象，且其余字段状态不被改成无效。
    assert fields["end_date"]["status"] == "UNAVAILABLE"
    assert fields["wage"]["status"] == "UNAVAILABLE"
    assert fields["contract_type"]["status"] == "UNAVAILABLE"


def test_contract_field_status_must_be_known():
    with pytest.raises(ValidationError):
        PlayerRecord.model_validate(
            {
                "name": "Bobby Thomas",
                "save_local_uid": "P1",
                "contract": {
                    "end_date": {
                        "value": "2029-06-30",
                        "status": "PROBABLY_FINE",
                        "source": "game_memory_person_expires",
                    }
                },
            }
        )


def test_contract_field_requires_source():
    with pytest.raises(ValidationError):
        PlayerRecord.model_validate(
            {
                "name": "Bobby Thomas",
                "save_local_uid": "P1",
                "contract": {"end_date": {"value": None, "status": "UNAVAILABLE", "source": ""}},
            }
        )
