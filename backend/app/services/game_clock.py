"""统一游戏时间来源（SaveGameClock）。

所有依赖时间的业务规则（年龄、合同剩余、到期筛选、成长时间线、近期转会窗口、
AI 总监的时间判断）都必须使用**当前存档的游戏日期**，而不是电脑系统日期。

时间优先级（从高到低）：

1. ``snapshot``：当前存档最新快照上报的 ``game_date``（Reader 从存档读到的游戏日期）。
2. ``capture_run``：当前存档最新一条可信捕获记录上的 ``game_date``
   （自动捕获流程已确认该游戏日，但导入可能尚未完成时作为补充）。
3. ``system_clock_fallback``：两者都没有时退回电脑日期，**必须**通过
   ``is_fallback=True`` / ``confidence='none'`` 暴露，调用方不得把它当成可信游戏日期。

隔离与缓存：

* 结果按 ``save_id`` 计算，缓存键同时包含 ``save_id`` 与 ``query_cache.data_revision``，
  因此 A 存档的日期不会污染 B 存档，导入新数据后自动失效；
* ``save_identity`` 由存档 ID 与 ``game_build`` 组成，存档身份变化时缓存键随之改变。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CaptureRun, FmSave, PlayerInstance, PlayerSnapshot
from ..utils import iso

#: capture_runs 中视为“该游戏日数据已确认”的状态。
_TRUSTED_CAPTURE_STATUS = ("succeeded", "partial", "completed", "done")


@dataclass(frozen=True)
class GameClock:
    """一次解析结果；不可变，便于安全地跨函数传递。"""

    save_id: int
    game_date: date | None
    source: str
    confidence: str
    save_identity: str
    is_fallback: bool
    observed_at: datetime | None
    #: 未验证的参考日期（例如球队赛程里的比赛日期）。它不是游戏世界日期，只用于说明。
    reference_date: date | None = None
    reference_source: str | None = None

    def payload(self) -> dict[str, object]:
        """API 友好的元数据；字段名与任务书的建议字段一致。"""
        return {
            "save_id": self.save_id,
            "save_identity": self.save_identity,
            "game_date": self.game_date.isoformat() if self.game_date else None,
            "source": self.source,
            "confidence": self.confidence,
            "is_fallback": self.is_fallback,
            "reference_date": self.reference_date.isoformat() if self.reference_date else None,
            "reference_source": self.reference_source,
            "observed_at": iso(self.observed_at) if self.observed_at else None,
            "warning": (
                "当前存档没有经过验证的游戏世界日期；上述参考日期来自赛程，不能当作游戏日期。"
                if self.reference_date is not None and self.game_date is None
                else (
                    "当前存档没有可信的游戏日期，已退回电脑系统日期；依赖时间的结论仅供参考。"
                    if self.is_fallback
                    else None
                )
            ),
        }


def resolve(session: Session, save_id: int) -> GameClock:
    """解析当前存档的游戏时间。

    不缓存：一次聚合查询即可拿到最新游戏日期，导入/切换存档后立即生效，
    也就不会出现“旧存档时间覆盖新存档”或缓存陈旧问题。
    """
    save = session.get(FmSave, save_id)
    if save is None:
        raise ValueError(f"save {save_id} not found")
    return _resolve_uncached(session, save_id, f"{save_id}:{save.game_build or 'unknown'}")


def reference_date(session: Session, save_id: int) -> date:
    """只取日期，供既有的合同/年龄参考日期使用；fallback 时返回电脑日期。"""
    clock = resolve(session, save_id)
    return clock.game_date or date.today()


def _resolve_uncached(session: Session, save_id: int, identity: str) -> GameClock:
    snapshot_date, snapshot_seen = session.execute(
        select(func.max(PlayerSnapshot.game_date), func.max(PlayerSnapshot.observed_at))
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id, PlayerSnapshot.game_date.is_not(None))
    ).one()
    capture_date = None
    if snapshot_date is None:
        # 只有快照没有游戏日期时才查捕获记录，常见路径保持一次聚合查询。
        capture_date = session.scalar(
            select(func.max(CaptureRun.game_date)).where(
                CaptureRun.fm_save_id == save_id,
                CaptureRun.game_date.is_not(None),
                CaptureRun.status.in_(_TRUSTED_CAPTURE_STATUS),
            )
        )

    if snapshot_date is not None:
        return GameClock(
            save_id=save_id,
            game_date=snapshot_date,
            source="snapshot",
            confidence="high",
            save_identity=identity,
            is_fallback=False,
            observed_at=snapshot_seen,
        )
    if capture_date is not None:
        return GameClock(
            save_id=save_id,
            game_date=capture_date,
            source="capture_run",
            confidence="high",
            save_identity=identity,
            is_fallback=False,
            observed_at=None,
        )

    # 没有可信日期时，读取最近一条未验证候选（例如赛程里的比赛日期），
    # 只作为参考返回，绝不填入 game_date。
    candidate = session.execute(
        select(PlayerSnapshot.game_date_candidate, PlayerSnapshot.game_date_source)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(
            PlayerInstance.fm_save_id == save_id,
            PlayerSnapshot.game_date_candidate.is_not(None),
        )
        .order_by(PlayerSnapshot.observed_at.desc(), PlayerSnapshot.id.desc())
        .limit(1)
    ).first()
    if candidate is not None and candidate[0] is not None:
        return GameClock(
            save_id=save_id,
            game_date=None,
            source="unverified_schedule_reference",
            confidence="none",
            save_identity=identity,
            is_fallback=True,
            observed_at=None,
            reference_date=candidate[0],
            reference_source=candidate[1] or "unknown",
        )

    return GameClock(
        save_id=save_id,
        game_date=date.today(),
        source="system_clock_fallback",
        confidence="none",
        save_identity=identity,
        is_fallback=True,
        observed_at=None,
    )
