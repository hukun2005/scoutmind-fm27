"""V6.6.1：俱乐部数量超过 SQLite 变量上限时，数据健康页不能 500。

真实存档 4 有 34,869 家俱乐部。旧实现把全部俱乐部 ID 作为 ``IN`` 参数，触发
``sqlite3.OperationalError: too many SQL variables``，导致「数据健康」页 HTTP 500。
"""

from __future__ import annotations

from sqlalchemy import insert

from app.models import Club
from app.services import user_experience
from tests.helpers import club_row, import_document, player_row, scan_document

CLUB_COUNT = 40_000  # 大于 SQLite 默认 32,766 个变量上限


def _bulk_clubs(db, save) -> None:
    db.execute(
        insert(Club),
        [
            {"fm_save_id": save.id, "uid": f"bulk-{index}", "name": f"Bulk Club {index}"}
            for index in range(CLUB_COUNT)
        ],
    )
    db.commit()


def test_data_health_handles_more_clubs_than_sqlite_variable_limit(db, save):
    document = scan_document(
        players=[player_row("P1", "One Player", club_uid="C1")],
        clubs=[club_row("C1", "Northbridge United", user_club=True)],
    )
    import_document(db, document)
    _bulk_clubs(db, save)

    health = user_experience.data_health(db, save)
    assert health["clubs"]["count"] >= CLUB_COUNT

    checks = {item["key"]: item for item in user_experience.diagnostics(db, save)["checks"]}
    assert checks["orphan_clubs"]["count"] == 0

    repair = user_experience.repair(db, save, dry_run=True)
    assert repair["dry_run"] is True
    assert repair["health"]["clubs"]["count"] >= CLUB_COUNT
