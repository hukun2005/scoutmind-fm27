"""V4.3.5：真实扫描载荷导入时补全存档缺失的游戏版本/构建号。

真实 FM27 扫描在 ``game`` 段给出 ``27.1 / 26620374``，但历史导入没有把它写回
``fm_saves``，UI 因此把真实存档显示为“未检测到版本”。这里锁定两个行为：

* 存档字段为空时，导入后用真实载荷补全；
* 存档已有值时，不被当前载荷覆盖（保留更早的真实读数，避免丢失可追溯性）。
"""

from __future__ import annotations

from app.ingestion.importer import ScanImporter
from app.ingestion.protocol import ScanPayload
from app.models import FmSave

from tests.helpers import player_row, scan_document

GAME = {"version": "27.1", "build": "26620374", "app_id": "4530370"}


def _import(db, save_id: int, scan_id: str, game: dict, players: list[dict]) -> None:
    document = scan_document(scan_id=scan_id, players=players)
    document["game"] = game
    ScanImporter(db).import_payload(save_id, ScanPayload.model_validate(document))
    db.commit()


def test_import_fills_missing_save_game_metadata(db, save: FmSave) -> None:
    save.game_version = None
    save.game_build = None
    db.commit()

    _import(db, save.id, "v435-game-fill", GAME, [player_row("A", "Player A")])

    refreshed = db.get(FmSave, save.id)
    assert refreshed is not None
    assert refreshed.game_version == "27.1"
    assert refreshed.game_build == "26620374"


def test_import_does_not_overwrite_existing_save_game_metadata(db, save: FmSave) -> None:
    save.game_version = "27.0.1"
    save.game_build = "26577676"
    db.commit()

    _import(db, save.id, "v435-game-keep", GAME, [player_row("B", "Player B")])

    refreshed = db.get(FmSave, save.id)
    assert refreshed is not None
    assert refreshed.game_version == "27.0.1"
    assert refreshed.game_build == "26577676"
