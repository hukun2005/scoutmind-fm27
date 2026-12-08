"""V6.6.11：存档起始边界持久化。"""

from __future__ import annotations

from datetime import date

from app.models import FmSave, Player, PlayerInstance, PlayerSnapshot
from app.services.market_initialization import save_start_date
from app.utils import utcnow


def test_save_start_boundary_persisted_on_save(db, save: FmSave):
    player = Player(full_name="Boundary Player", normalized_name="boundary player")
    db.add(player)
    db.flush()
    instance = PlayerInstance(player_id=player.id, fm_save_id=save.id, save_local_uid="boundary-1")
    db.add(instance)
    db.flush()
    db.add(
        PlayerSnapshot(
            player_instance_id=instance.id,
            observed_at=utcnow(),
            game_date=date(2026, 8, 8),
            age=20,
            ca=120,
            pa=150,
            position="ST",
            source="test",
        )
    )
    db.commit()

    assert save_start_date(db, save.id) == date(2026, 8, 8)
    db.refresh(save)
    assert save.start_game_date == date(2026, 8, 8)
    assert save.start_season == "2026/27"
