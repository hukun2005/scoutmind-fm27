"""统一游戏时间来源（SaveGameClock）。

所有依赖时间的业务规则（年龄、合同剩余、到期筛选、成长时间线、近期转会窗口、
AI 总监的时间判断）都必须使用**当前存档的游戏日期**，而不是电脑系统日期。

时间优先级（从高到低）：

1. ``snapshot``：当前存档最新快照上报的 ``game_date``（Reader 从存档读到的游戏日期）。
2. ``capture_run``：当前存档最新一条可信捕获记录上的 ``game_date``
   （自动捕获流程已确认该游戏日，但导入可能尚未完成时作为补充）。
3. ``unverified_schedule_reference``：只有未验证候选（例如赛程比赛日期）时，
   它只作为 ``reference_date`` 暴露，绝不填进 ``game_date``。
4. ``system_clock_fallback``：没有任何日期时退回电脑日期，**必须**通过
   ``is_fallback=True`` / ``confidence='none'`` / ``trust=SYSTEM_FALLBACK`` 暴露。

V4.3.7 起，``GameClock`` 额外提供：

* ``trust``：显式可信等级（``VERIFIED_GAME_DATE`` / ``OCR_VERIFIED_GAME_DATE`` /
  ``SAVE_VERIFIED_GAME_DATE`` / ``SYSTEM_FALLBACK`` / ``UNKNOWN``）；
* ``is_verified``：只有经过验证的来源才为 ``True``；
* ``evidence`` / ``failure_reason``：证据与失败原因，便于前端与诊断说明。

业务代码应使用 :func:`trusted_date`（不可信时返回 ``None``），而不是
:func:`reference_date`（为兼容旧调用仍会返回电脑日期）。本模块通过
:func:`time_sensitive_available` 与 :meth:`GameClock.to_meta` 暴露“游戏日期不可用，
部分时间相关分析已暂停”的状态。

隔离与缓存：

* 结果按 ``save_id`` 计算，缓存键同时包含 ``save_id`` 与 ``query_cache.data_revision``，
  因此 A 存档的日期不会污染 B 存档，导入新数据后自动失效；
* ``save_identity`` 由存档 ID 与 ``game_build`` 组成，存档身份变化时缓存键随之改变。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CaptureRun, FmSave, PlayerInstance, PlayerSnapshot
from ..utils import iso

#: capture_runs 中视为“该游戏日数据已确认”的状态。
_TRUSTED_CAPTURE_STATUS = ("succeeded", "partial", "completed", "done")


class GameDateTrust(str, Enum):
    """游戏日期的可信等级。

    只有前三种代表“可信的游戏世界日期”；``SYSTEM_FALLBACK`` 与 ``UNKNOWN``
    绝不能用于年龄、合同剩余、转会窗口等时间相关结论。
    """

    VERIFIED_GAME_DATE = "VERIFIED_GAME_DATE"
    OCR_VERIFIED_GAME_DATE = "OCR_VERIFIED_GAME_DATE"
    SAVE_VERIFIED_GAME_DATE = "SAVE_VERIFIED_GAME_DATE"
    SYSTEM_FALLBACK = "SYSTEM_FALLBACK"
    UNKNOWN = "UNKNOWN"


#: 允许参与业务时间计算的信任等级。
_VERIFIED_TRUST = frozenset(
    {
        GameDateTrust.VERIFIED_GAME_DATE,
        GameDateTrust.OCR_VERIFIED_GAME_DATE,
        GameDateTrust.SAVE_VERIFIED_GAME_DATE,
    }
)


def _trust_from_source(source: str | None, status: str | None) -> GameDateTrust:
    """把上游来源标记映射为可信等级。

    旧载荷没有来源标记（``protocol_game_date`` 或空）时按已验证处理，因为协议层只允许
    ``verified`` 的日期落库；新 Reader 会带上 ``screen_ocr`` / ``save_file`` 等标记。
    """
    normalized = (source or "").strip().lower()
    if status is not None and status.strip().lower() not in {"verified", "protocol_game_date"}:
        # 理论上不该出现：未验证日期不会写入 game_date。防御性标记为未知，不参与计算。
        return GameDateTrust.UNKNOWN
    if "ocr" in normalized or "screen" in normalized:
        return GameDateTrust.OCR_VERIFIED_GAME_DATE
    if "save" in normalized:
        return GameDateTrust.SAVE_VERIFIED_GAME_DATE
    return GameDateTrust.VERIFIED_GAME_DATE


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
    #: V4.3.7：显式可信等级。
    trust: GameDateTrust = GameDateTrust.UNKNOWN
    #: V4.3.7：证据链（来源、状态、构建号等），不包含任何猜测。
    evidence: tuple[str, ...] = ()
    #: V4.3.7：不可信时的失败原因；可信时为 ``None``。
    failure_reason: str | None = None

    @property
    def is_verified(self) -> bool:
        """只有经过验证且确有日期时才为真。"""
        return self.game_date is not None and self.trust in _VERIFIED_TRUST

    def payload(self) -> dict[str, object]:
        """API 友好的元数据；字段名与任务书的建议字段一致。"""
        return {
            "save_id": self.save_id,
            "save_identity": self.save_identity,
            "game_date": self.game_date.isoformat() if self.game_date else None,
            "source": self.source,
            "confidence": self.confidence,
            "is_fallback": self.is_fallback,
            "is_verified": self.is_verified,
            "trust": self.trust.value,
            "evidence": list(self.evidence),
            "failure_reason": self.failure_reason,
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

    def to_meta(self) -> dict[str, object]:
        """业务结论附带的日期元数据；前端据此显示“部分时间相关分析已暂停”。"""
        return {
            "game_date": self.game_date.isoformat() if self.is_verified and self.game_date else None,
            "trust": self.trust.value,
            "is_verified": self.is_verified,
            "reference_date": self.reference_date.isoformat() if self.reference_date else None,
            "time_sensitive_available": self.is_verified,
            "notice": (
                None
                if self.is_verified
                else "游戏日期暂不可用，部分时间相关分析已暂停。"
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


def trusted_date(session: Session, save_id: int) -> date | None:
    """只返回**可信**的游戏日期；只有系统日期或未验证候选时返回 ``None``。

    这是业务时间计算应使用的入口；调用方必须在 ``None`` 时暂停相关计算或明确标注未知。
    """
    clock = resolve(session, save_id)
    return clock.game_date if clock.is_verified else None


def time_sensitive_available(session: Session, save_id: int) -> bool:
    """该存档当前是否具备可信游戏日期，可用于时间相关分析。"""
    return resolve(session, save_id).is_verified


def reference_date(session: Session, save_id: int) -> date:
    """兼容旧调用：返回可信游戏日期，缺失时退回电脑日期。

    新代码请使用 :func:`trusted_date`；只有确实需要“一个参考日期”且能接受系统回退的
    展示逻辑才可以使用本函数，并且必须同时读取 :func:`resolve` 的 ``is_verified``。
    """
    clock = resolve(session, save_id)
    return clock.game_date or date.today()


def _resolve_uncached(session: Session, save_id: int, identity: str) -> GameClock:
    snapshot_row = session.execute(
        select(
            PlayerSnapshot.game_date,
            PlayerSnapshot.game_date_status,
            PlayerSnapshot.game_date_source,
            PlayerSnapshot.observed_at,
        )
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id, PlayerSnapshot.game_date.is_not(None))
        .order_by(PlayerSnapshot.observed_at.desc(), PlayerSnapshot.id.desc())
        .limit(1)
    ).first()
    capture_date = None
    if snapshot_row is None:
        # 只有快照没有游戏日期时才查捕获记录，常见路径保持一次聚合查询。
        capture_date = session.scalar(
            select(func.max(CaptureRun.game_date)).where(
                CaptureRun.fm_save_id == save_id,
                CaptureRun.game_date.is_not(None),
                CaptureRun.status.in_(_TRUSTED_CAPTURE_STATUS),
            )
        )

    if snapshot_row is not None:
        snapshot_date, status, source, seen = snapshot_row
        trust = _trust_from_source(source, status)
        return GameClock(
            save_id=save_id,
            game_date=snapshot_date,
            source="snapshot",
            confidence="high" if trust in _VERIFIED_TRUST else "none",
            save_identity=identity,
            is_fallback=trust not in _VERIFIED_TRUST,
            observed_at=seen,
            trust=trust,
            evidence=(
                f"snapshot_game_date_status={status or 'legacy_verified'}",
                f"snapshot_game_date_source={source or 'unspecified'}",
            ),
            failure_reason=None if trust in _VERIFIED_TRUST else "snapshot_date_status_not_verified",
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
            trust=GameDateTrust.VERIFIED_GAME_DATE,
            evidence=("capture_run_status_trusted",),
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
            trust=GameDateTrust.UNKNOWN,
            evidence=(f"unverified_candidate_source={candidate[1] or 'unknown'}",),
            failure_reason="only_unverified_candidate_date",
        )

    return GameClock(
        save_id=save_id,
        game_date=date.today(),
        source="system_clock_fallback",
        confidence="none",
        save_identity=identity,
        is_fallback=True,
        observed_at=None,
        trust=GameDateTrust.SYSTEM_FALLBACK,
        evidence=("no_verified_date_in_save",),
        failure_reason="no_game_date_source_available",
    )
