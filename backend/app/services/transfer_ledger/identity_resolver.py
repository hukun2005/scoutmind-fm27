"""存档身份解析：球员选择子 → 球员 UID，team_id → 俱乐部 UID（只读）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass
class SaveIdentityResolver:
    """封装 fmsave 的只读身份索引。调用方负责 ``close()``。"""

    save_path: Path

    def __post_init__(self) -> None:
        import fmsave

        self.save = fmsave.open(str(self.save_path), strict=False)
        self.info = self.save.info
        self.build: str | None = getattr(self.info, "build", None)
        self.game_date: date | None = getattr(self.info, "game_date", None)
        self.players_by_uid = {int(player.uid): player for player in self.save.players()}
        context = self.save._context
        records = context._cache.get("player_records")
        if records is None:
            self.save.players()
            records = context._cache.get("player_records")
        self.player_records = records
        club_index = context._cache.get("club_index")
        if club_index is None:
            club_index = context.club_index
        self.club_index = club_index
        self._nations: dict[int, str] = {}
        try:
            for nation in self.save.nations():
                uid = getattr(nation, "uid", None)
                name = getattr(nation, "name", None)
                if uid is not None and name:
                    self._nations[int(uid)] = str(name)
        except Exception:  # noqa: BLE001 - 国家名不是账本必需字段
            self._nations = {}

    # ------------------------------------------------------------------ 球员
    def player_uid_for_selector(self, selector: int) -> str | None:
        if not self.player_records or selector <= 0:
            return None
        position = self.player_records.position_by_pindex.get(selector - 1)
        if position is None:
            return None
        return str(int(self.player_records.uids[position]))

    def player_name(self, player_uid: str | None) -> str | None:
        if not player_uid:
            return None
        player = self.players_by_uid.get(int(player_uid))
        return getattr(player, "name", None) if player is not None else None

    def player_current_club_uid(self, player_uid: str | None) -> str | None:
        if not player_uid:
            return None
        player = self.players_by_uid.get(int(player_uid))
        if player is None or player.club_uid is None:
            return None
        return str(int(player.club_uid))

    def player_age(self, player_uid: str | None) -> int | None:
        if not player_uid:
            return None
        player = self.players_by_uid.get(int(player_uid))
        return int(player.age) if player is not None and player.age is not None else None

    # ---------------------------------------------------------------- 俱乐部
    def club_uid_for_team(self, team_id: int | None) -> str | None:
        if team_id is None or team_id in (0, 0xFFFFFFFF):
            return None
        owner = self.club_index.affiliate_team_to_club.get(team_id) or (
            self.club_index.team_to_club.get(team_id)
        )
        if owner is None:
            return None
        return str(int(owner[0]))

    def club(self, club_uid: str | None):
        if not club_uid:
            return None
        return self.club_index.club_by_uid.get(int(club_uid))

    def club_name(self, club_uid: str | None) -> str | None:
        club = self.club(club_uid)
        return getattr(club, "name", None) if club is not None else None

    def club_nation_id(self, club_uid: str | None) -> int | None:
        club = self.club(club_uid)
        nation_id = getattr(club, "nation_id", None) if club is not None else None
        return int(nation_id) if nation_id is not None else None

    def nation_name(self, nation_id: int | None) -> str | None:
        return self._nations.get(nation_id) if nation_id is not None else None

    def close(self) -> None:
        try:
            self.save.close()
        except Exception:  # noqa: BLE001
            pass
