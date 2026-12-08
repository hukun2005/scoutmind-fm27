"""按最近一次真实扫描报文核对「我的俱乐部」（V6.6）。

真实存档验收发现：同一存档内换队后，``fm_saves.user_club_id`` 仍指向旧球队，而球员数据已按新
报文写入，导致阵容分析读不到本队球员。扫描报文的 ``meta.myClub`` / ``meta.myClubUid`` 是游戏
自身给出的最强证据；这里只读报文头部（``meta`` 是第一个键），不加载整份 dump。

安全边界：
* 只读打开报文文件，绝不修改；
* 只在 ``user_club_source`` 不是 ``manual`` 时更新；
* 找不到对应俱乐部时保持原值并如实返回原因。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clubs import SOURCE_PAYLOAD_CLUBS
from ..clubs.resolver import ClubResolver, normalize_name
from ..config import settings
from ..models import Club, FmSave, ImportJob

_META_PATTERN = re.compile(r'"myClub"\s*:\s*"([^"]+)"')
_UID_PATTERN = re.compile(r'"myClubUid"\s*:\s*(\d+)')
_HEADER_BYTES = 64 * 1024


def _read_payload_meta(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        raw = handle.read(_HEADER_BYTES)
    text = raw.decode("utf-8", errors="ignore")
    meta: dict[str, Any] = {}
    name = _META_PATTERN.search(text)
    uid = _UID_PATTERN.search(text)
    if name:
        meta["myClub"] = name.group(1)
    if uid:
        meta["myClubUid"] = int(uid.group(1))
    return meta


def _row_uid(club_name: str) -> str:
    """与 FMSuperScout 适配器一致的俱乐部 UID（``fs-<slug>``）。"""
    import hashlib
    import unicodedata

    normalized = unicodedata.normalize("NFKC", club_name).strip().casefold()
    slug = re.sub(r"[^\w]+", "-", normalized, flags=re.UNICODE).strip("-_")
    if not slug:
        slug = hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:16]
    if len(slug) > 56:
        slug = f"{slug[:40]}-{hashlib.sha1(normalized.encode('utf-8')).hexdigest()[:12]}"
    return f"fs-{slug}"


def reconcile_user_club(session: Session, save_id: int) -> dict[str, Any]:
    """读取该存档最近一次扫描报文的 myClub，必要时更新本队指针。"""
    save = session.get(FmSave, save_id)
    if save is None:
        return {"status": "save_missing", "changed": False}
    if save.user_club_source == "manual":
        return {"status": "manual_override", "changed": False, "reason": "用户手动指定，自动核对不覆盖"}

    job = session.scalar(
        select(ImportJob)
        .where(ImportJob.fm_save_id == save_id, ImportJob.raw_payload_path.is_not(None))
        .order_by(ImportJob.received_at.desc(), ImportJob.id.desc())
        .limit(1)
    )
    if job is None or not job.raw_payload_path:
        return {"status": "payload_missing", "changed": False}

    data_dir = Path(settings.data_dir).resolve()
    path = Path(job.raw_payload_path)
    try:
        resolved = path.resolve()
    except OSError:
        return {"status": "payload_unreadable", "changed": False}
    if data_dir not in resolved.parents or not resolved.is_file():
        return {"status": "payload_outside_data_dir", "changed": False, "path": str(resolved)}

    meta = _read_payload_meta(resolved)
    name = meta.get("myClub")
    if not name:
        return {"status": "my_club_missing", "changed": False}

    candidates: list[Club] = []
    for uid in (_row_uid(str(name)), str(meta.get("myClubUid") or "")):
        if not uid:
            continue
        club = session.scalar(
            select(Club).where(Club.fm_save_id == save_id, Club.uid == uid)
        )
        if club is not None:
            candidates.append(club)
            break
    if not candidates:
        normalized = normalize_name(str(name))
        club = session.scalar(
            select(Club).where(Club.fm_save_id == save_id, Club.normalized_name == normalized)
        )
        if club is not None:
            candidates.append(club)
    if not candidates:
        return {"status": "club_not_found", "changed": False, "my_club": name}

    club = candidates[0]
    changed = save.user_club_id != club.id
    if changed:
        ClubResolver(session, save_id).set_user_club(club.id, source=SOURCE_PAYLOAD_CLUBS)
        session.commit()
    return {
        "status": "ok",
        "changed": changed,
        "club_id": club.id,
        "club_name": club.name,
        "my_club": name,
        "my_club_uid": meta.get("myClubUid"),
        "payload": str(resolved),
        "payload_scan_id": job.scan_id,
    }
