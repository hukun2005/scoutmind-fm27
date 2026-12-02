"""真实存档身份绑定（V4.5.1）。

V4.5.0 已经能发现存档、建立快照；本模块解决“**到底读的是不是用户当前打开的存档**”。

四层身份必须分开，不能混为一谈：

* ``FileIdentity``：磁盘文件身份（路径、大小、修改时间、头部指纹、内容哈希）。
* ``SaveIdentity``：游戏存档逻辑身份（内部名称、构建、游戏日期、可选内部 ID）。
* ``RuntimeSessionIdentity``：当前运行的游戏会话（进程、构建、游戏日期、经理、俱乐部）。
* ``ManagerCareerIdentity``：经理任职上下文（经理 + 俱乐部 + 任职日期）。

判定原则：

* 文件修改时间**永远不是**决定性证据，只能作为辅助排序；
* 文件被游戏占用（lock）也只是辅助信号；
* 只有多个**相互独立**的字段同时匹配，或者“唯一可加载存档 + 可读内部元数据”，
  才允许 ``VERIFIED``；
* 多个候选无法消歧时必须 ``AMBIGUOUS``，此时允许只读研究，但禁止写入活动事实库；
* 同一路径的内容变化（游戏另存为）标记 ``STALE``，必须重新匹配，不能沿用旧身份。

本模块是纯逻辑：不访问数据库、不复制文件、不改动存档。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Iterable, Mapping

from .save_discovery import DiscoveryResult, SaveCandidate

#: 任务书要求的统一身份状态。
DISCOVERED = "DISCOVERED"
MATCHING = "MATCHING"
VERIFIED = "VERIFIED"
AMBIGUOUS = "AMBIGUOUS"
STALE = "STALE"
MISMATCHED = "MISMATCHED"
UNAVAILABLE = "UNAVAILABLE"

IDENTITY_STATUSES = (
    DISCOVERED,
    MATCHING,
    VERIFIED,
    AMBIGUOUS,
    STALE,
    MISMATCHED,
    UNAVAILABLE,
)

#: 只有该状态允许自动写入 / 让 AI 学习当前存档事实。
WRITABLE_STATUSES = frozenset({VERIFIED})
#: 这些状态允许继续只读研究（不能写活动事实库）。
READ_ONLY_STATUSES = frozenset({DISCOVERED, MATCHING, AMBIGUOUS, STALE, VERIFIED})

#: 运行时字段权重。修改时间与锁文件刻意设为 0：它们只用于解释，不参与判定。
FIELD_WEIGHTS = {
    "manager_uid": 3.0,
    "club_uid": 3.0,
    "game_date": 2.5,
    "manager_name": 2.0,
    "club_name": 2.0,
    "save_name": 1.0,
    "build": 1.0,
    "file_locked": 0.0,
    "modified_at": 0.0,
}

#: 判定“多个独立字段匹配”时，至少需要几个非零权重字段同时成立。
MIN_INDEPENDENT_MATCHES = 2
#: 归一化分数达到该值才可能进入 VERIFIED。
VERIFIED_SCORE_THRESHOLD = 0.75


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _norm_name(value: str | None) -> str:
    if not value:
        return ""
    name = value.strip().lower()
    for suffix in (".fm", ".sav"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
    return " ".join(name.split())


def _norm_build(value: str | None) -> str:
    return (value or "").strip().lower().replace(" ", "")


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


@dataclass(frozen=True)
class FileIdentity:
    """磁盘文件身份：只描述“这个文件”，不声称它是当前存档。"""

    path: str
    size_bytes: int
    modified_at: datetime
    header_fingerprint: str | None
    sha256: str | None = None
    is_locked: bool | None = None

    @property
    def strength(self) -> str:
        if self.sha256:
            return "strong"
        if self.header_fingerprint:
            return "medium"
        return "weak"

    @property
    def file_key(self) -> str:
        basis = self.sha256 or self.header_fingerprint or f"{self.path}:{self.size_bytes}"
        return "file:v1:" + _sha256(basis)[:32]

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "size_bytes": self.size_bytes,
            "modified_at": self.modified_at.isoformat(),
            "header_fingerprint": self.header_fingerprint,
            "sha256": self.sha256,
            "is_locked": self.is_locked,
            "strength": self.strength,
            "file_key": self.file_key,
        }


@dataclass(frozen=True)
class SaveIdentity:
    """游戏存档逻辑身份：由内部元数据 + 文件身份共同构成。"""

    file: FileIdentity
    save_name: str | None = None
    game: str | None = None
    build: str | None = None
    game_date: str | None = None
    internal_save_id: str | None = None
    metadata_status: str = "not_probed"
    #: 由读取器/探针从该候选存档内部读到的任职上下文（可选）。
    #: 这些字段用于匹配当前会话，但不参与 ``logical_key``：经理换俱乐部不等于换存档。
    manager_uid: str | None = None
    manager_name: str | None = None
    club_uid: str | None = None
    club_name: str | None = None

    @property
    def logical_key(self) -> str:
        """稳定逻辑键：同一存档多次保存必须保持同键，不同存档必须不同键。

        优先级：内部存档 ID > 内部元数据（存档名 + 构建 + 规范路径）。

        **不使用内容哈希**：内容哈希每次保存都会变化，属于 ``FileIdentity.file_key``；
        若把它当逻辑身份，A→B→A 会退化成三个不同存档。
        fmsave 目前不暴露稳定的内部 GUID，因此元数据层用规范路径作为“存档槽位”锚点；
        同一路径被换成不同存档名时仍会得到新键（存档名参与计算）。
        """
        if self.internal_save_id:
            basis = f"saveid:{self.internal_save_id}"
        elif self.metadata_status == "ok":
            basis = "meta:{}|{}|{}".format(
                _norm_name(self.save_name),
                _norm_build(self.build),
                str(self.file.path).replace("\\", "/").strip().lower(),
            )
        else:
            # 没有内部元数据时只能退化为文件路径；此时身份强度为 weak，不允许自动写入。
            basis = "path:" + str(self.file.path).replace("\\", "/").strip().lower()
        return "si:v1:" + _sha256(basis)[:40]

    @property
    def strength(self) -> str:
        if self.internal_save_id:
            return "strong"
        if self.file.sha256:
            return "strong"
        if self.metadata_status == "ok" and self.file.header_fingerprint:
            return "medium"
        return "weak"

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file.to_dict(),
            "save_name": self.save_name,
            "game": self.game,
            "build": self.build,
            "game_date": self.game_date,
            "internal_save_id": self.internal_save_id,
            "metadata_status": self.metadata_status,
            "manager_uid": self.manager_uid,
            "manager_name": self.manager_name,
            "club_uid": self.club_uid,
            "club_name": self.club_name,
            "logical_key": self.logical_key,
            "strength": self.strength,
        }


@dataclass(frozen=True)
class RuntimeSessionIdentity:
    """当前运行的游戏会话。没有读取器/内存证据时字段保持 ``None``，绝不猜测。"""

    available: bool = False
    process_id: int | None = None
    process_started_at: datetime | None = None
    game_build: str | None = None
    game_date: str | None = None
    manager_uid: str | None = None
    manager_name: str | None = None
    club_uid: str | None = None
    club_name: str | None = None
    loaded_save_name: str | None = None
    source: str = "none"
    observed_at: datetime | None = None

    @property
    def evidence_count(self) -> int:
        return sum(
            1
            for value in (
                self.manager_uid,
                self.club_uid,
                self.game_date,
                self.manager_name,
                self.club_name,
                self.loaded_save_name,
                self.game_build,
            )
            if value
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "process_id": self.process_id,
            "process_started_at": self.process_started_at.isoformat()
            if self.process_started_at
            else None,
            "game_build": self.game_build,
            "game_date": self.game_date,
            "manager_uid": self.manager_uid,
            "manager_name": self.manager_name,
            "club_uid": self.club_uid,
            "club_name": self.club_name,
            "loaded_save_name": self.loaded_save_name,
            "source": self.source,
            "observed_at": self.observed_at.isoformat() if self.observed_at else None,
        }


@dataclass(frozen=True)
class ManagerCareerIdentity:
    """经理任职上下文。经理换俱乐部时这是一个新上下文，但存档身份不变。"""

    manager_uid: str | None = None
    manager_name: str | None = None
    club_uid: str | None = None
    club_name: str | None = None
    started_on: date | None = None
    source: str = "none"

    @property
    def career_key(self) -> str:
        basis = "career:{}|{}|{}|{}|{}".format(
            self.manager_uid or _norm_name(self.manager_name),
            self.club_uid or _norm_name(self.club_name),
            self.started_on.isoformat() if self.started_on else "",
            self.manager_uid or "",
            self.club_uid or "",
        )
        return _sha256(basis)[:32]

    def to_dict(self) -> dict[str, Any]:
        return {
            "manager_uid": self.manager_uid,
            "manager_name": self.manager_name,
            "club_uid": self.club_uid,
            "club_name": self.club_name,
            "started_on": self.started_on.isoformat() if self.started_on else None,
            "source": self.source,
            "career_key": self.career_key,
        }


@dataclass(frozen=True)
class MatchEvidence:
    """一条字段级匹配证据。``matched=None`` 表示该字段无法比较。"""

    field: str
    candidate_value: str | None
    runtime_value: str | None
    matched: bool | None
    weight: float
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "candidate_value": self.candidate_value,
            "runtime_value": self.runtime_value,
            "matched": self.matched,
            "weight": self.weight,
            "note": self.note,
        }


@dataclass(frozen=True)
class CandidateMatch:
    """一个候选存档的匹配报告（含匹配依据与置信度）。"""

    candidate: SaveCandidate
    save_identity: SaveIdentity
    evidence: tuple[MatchEvidence, ...]
    score: float
    independent_matches: int
    conflicts: int
    confidence: str
    excluded: bool = False
    exclusion_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.candidate.path),
            "file_name": self.candidate.path.name,
            "size_bytes": self.candidate.size_bytes,
            "modified_at": self.candidate.modified_at.isoformat(),
            "is_rolling_backup": self.candidate.is_rolling_backup,
            "is_locked": self.candidate.is_locked,
            "save_identity": self.save_identity.to_dict(),
            "evidence": [item.to_dict() for item in self.evidence],
            "score": round(self.score, 4),
            "independent_matches": self.independent_matches,
            "conflicts": self.conflicts,
            "confidence": self.confidence,
            "excluded": self.excluded,
            "exclusion_reason": self.exclusion_reason,
        }


@dataclass(frozen=True)
class SaveBindingResult:
    """一次身份匹配的最终结论。"""

    status: str
    confidence: str
    selected: CandidateMatch | None
    candidates: tuple[CandidateMatch, ...]
    runtime: RuntimeSessionIdentity
    career: ManagerCareerIdentity
    reasons: tuple[str, ...]
    previous_logical_key: str | None = None
    stale_reason: str | None = None
    matched_at: datetime | None = None

    @property
    def logical_key(self) -> str | None:
        return self.selected.save_identity.logical_key if self.selected else None

    @property
    def can_auto_write(self) -> bool:
        return self.status in WRITABLE_STATUSES

    @property
    def can_read_only(self) -> bool:
        return self.status in READ_ONLY_STATUSES

    @property
    def write_blockers(self) -> tuple[str, ...]:
        if self.can_auto_write:
            return ()
        blockers = [f"存档身份状态为 {self.status}，只有 VERIFIED 才能自动写入活动事实库。"]
        if self.status == AMBIGUOUS:
            blockers.append("存在多个候选存档且运行时证据不足以消歧；禁止自动选择或覆盖当前存档。")
        if self.status == MISMATCHED:
            blockers.append("运行时字段与磁盘候选相互矛盾；请确认游戏实际载入的存档。")
        if self.status == STALE:
            blockers.append("磁盘内容已变化，旧身份过期；需要重新匹配后才能写入。")
        return tuple(blockers)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "confidence": self.confidence,
            "logical_key": self.logical_key,
            "selected": self.selected.to_dict() if self.selected else None,
            "candidates": [item.to_dict() for item in self.candidates],
            "runtime": self.runtime.to_dict(),
            "career": self.career.to_dict(),
            "reasons": list(self.reasons),
            "previous_logical_key": self.previous_logical_key,
            "stale_reason": self.stale_reason,
            "matched_at": self.matched_at.isoformat() if self.matched_at else None,
            "can_auto_write": self.can_auto_write,
            "can_read_only": self.can_read_only,
            "write_blockers": list(self.write_blockers),
        }


def file_identity(candidate: SaveCandidate) -> FileIdentity:
    return FileIdentity(
        path=str(candidate.path),
        size_bytes=candidate.size_bytes,
        modified_at=candidate.modified_at,
        header_fingerprint=candidate.header_fingerprint,
        sha256=candidate.content_hash,
        is_locked=candidate.is_locked,
    )


def save_identity(
    candidate: SaveCandidate,
    *,
    internal_save_id: str | None = None,
    context: Mapping[str, Any] | None = None,
) -> SaveIdentity:
    context = context or {}
    return SaveIdentity(
        file=file_identity(candidate),
        save_name=candidate.save_name,
        game=candidate.game,
        build=candidate.build,
        game_date=candidate.game_date,
        internal_save_id=internal_save_id or context.get("internal_save_id"),
        metadata_status=candidate.metadata_status,
        manager_uid=_optional_text(context.get("manager_uid")),
        manager_name=_optional_text(context.get("manager_name")),
        club_uid=_optional_text(context.get("club_uid")),
        club_name=_optional_text(context.get("club_name")),
    )


def _compare(
    field_name: str,
    candidate_value: str | None,
    runtime_value: str | None,
    *,
    normalize=lambda value: value,
    note: str = "",
) -> MatchEvidence:
    weight = FIELD_WEIGHTS.get(field_name, 0.0)
    if not candidate_value or not runtime_value:
        return MatchEvidence(field_name, candidate_value, runtime_value, None, weight, note)
    matched = normalize(candidate_value) == normalize(runtime_value)
    return MatchEvidence(field_name, candidate_value, runtime_value, matched, weight, note)


def match_candidate(
    candidate: SaveCandidate,
    runtime: RuntimeSessionIdentity,
    *,
    internal_save_id: str | None = None,
    context: Mapping[str, Any] | None = None,
) -> CandidateMatch:
    """对一个候选逐字段比较，输出证据、分数与置信度。

    分数字母：所有可比字段权重和作为分母；只统计 ``matched=True`` 的权重。
    冲突字段单独计数，冲突不会被“其他字段匹配”掩盖。

    ``context`` 是该候选存档内部读到的经理/俱乐部信息（可选）；没有时对应字段
    保持“无法比较”，绝不用其他候选或猜测值填充。
    """
    identity = save_identity(candidate, internal_save_id=internal_save_id, context=context)
    evidence: list[MatchEvidence] = []

    if candidate.is_rolling_backup:
        return CandidateMatch(
            candidate=candidate,
            save_identity=identity,
            evidence=(),
            score=0.0,
            independent_matches=0,
            conflicts=0,
            confidence="none",
            excluded=True,
            exclusion_reason="滚动备份不是可加载的当前存档候选",
        )
    if candidate.size_bytes <= 0 or candidate.header_fingerprint is None:
        return CandidateMatch(
            candidate=candidate,
            save_identity=identity,
            evidence=(),
            score=0.0,
            independent_matches=0,
            conflicts=0,
            confidence="none",
            excluded=True,
            exclusion_reason="文件为空或无法读取文件头",
        )

    if runtime.available:
        evidence.append(
            _compare(
                "manager_uid",
                identity.manager_uid,
                runtime.manager_uid,
                note="候选存档未提供经理 UID，无法比较",
            )
        )
        evidence.append(
            _compare(
                "club_uid",
                identity.club_uid,
                runtime.club_uid,
                note="候选存档未提供俱乐部 UID，无法比较",
            )
        )
        evidence.append(_compare("game_date", candidate.game_date, runtime.game_date))
        evidence.append(
            _compare(
                "manager_name",
                identity.manager_name,
                runtime.manager_name,
                normalize=_norm_name,
                note="候选存档未提供经理，无法比较",
            )
        )
        evidence.append(
            _compare(
                "club_name",
                identity.club_name,
                runtime.club_name,
                normalize=_norm_name,
                note="候选存档未提供俱乐部，无法比较",
            )
        )
        evidence.append(
            _compare("save_name", candidate.save_name or candidate.path.stem, runtime.loaded_save_name)
        )
        evidence.append(_compare("build", candidate.build, runtime.game_build, normalize=_norm_build))
    else:
        evidence.append(
            MatchEvidence("runtime", None, None, None, 0.0, "没有可验证的运行时证据；不能仅凭文件判定当前存档")
        )

    # 辅助信号：只解释，不计分。
    evidence.append(
        MatchEvidence(
            "file_locked",
            str(candidate.is_locked),
            None,
            None,
            0.0,
            "文件被游戏占用只是辅助信号，不构成身份验证",
        )
    )
    evidence.append(
        MatchEvidence(
            "modified_at",
            candidate.modified_at.isoformat(),
            None,
            None,
            0.0,
            "修改时间只用于排序，绝不作为当前存档的唯一判断依据",
        )
    )

    comparable = [item for item in evidence if item.weight > 0 and item.matched is not None]
    total_weight = sum(item.weight for item in comparable)
    matched_weight = sum(item.weight for item in comparable if item.matched)
    conflicts = sum(1 for item in comparable if item.matched is False)
    independent = sum(1 for item in comparable if item.matched)
    score = matched_weight / total_weight if total_weight else 0.0

    if not runtime.available or total_weight == 0:
        confidence = "none"
    elif score >= 0.75 and conflicts == 0:
        confidence = "high"
    elif score >= 0.5:
        confidence = "medium"
    elif score > 0:
        confidence = "low"
    else:
        confidence = "none"

    return CandidateMatch(
        candidate=candidate,
        save_identity=identity,
        evidence=tuple(evidence),
        score=score,
        independent_matches=independent,
        conflicts=conflicts,
        confidence=confidence,
    )


@dataclass
class RuntimeSaveMatcher:
    """在发现结果与运行时证据之间做多字段匹配。

    ``previous_logical_key`` 用于识别同一路径内容已变化（``STALE``）；
    ``previous_path`` 用于区分“同一文件被另存”与“切换到另一个存档”。
    """

    previous_logical_key: str | None = None
    previous_path: str | None = None
    previous_sha256: str | None = None
    #: 允许把“唯一可加载存档 + 可读内部元数据”判为 VERIFIED。
    allow_single_candidate_verified: bool = True

    def match(
        self,
        discovery: DiscoveryResult,
        runtime: RuntimeSessionIdentity | None = None,
        *,
        career: ManagerCareerIdentity | None = None,
        internal_save_ids: dict[str, str] | None = None,
        save_contexts: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> SaveBindingResult:
        runtime = runtime or RuntimeSessionIdentity()
        career = career or ManagerCareerIdentity()
        internal_ids = {str(key).lower(): value for key, value in (internal_save_ids or {}).items()}
        contexts = {
            str(key).lower(): value for key, value in (save_contexts or {}).items()
        }

        reports = [
            match_candidate(
                candidate,
                runtime,
                internal_save_id=internal_ids.get(str(candidate.path).lower()),
                context=contexts.get(str(candidate.path).lower()),
            )
            for candidate in discovery.candidates
        ]
        viable = [item for item in reports if not item.excluded]
        reasons: list[str] = []
        matched_at = datetime.now().astimezone()

        if not discovery.candidates:
            return SaveBindingResult(
                status=UNAVAILABLE,
                confidence="none",
                selected=None,
                candidates=(),
                runtime=runtime,
                career=career,
                reasons=("没有发现任何 .fm/.sav 存档",),
                previous_logical_key=self.previous_logical_key,
                matched_at=matched_at,
            )
        if not viable:
            return SaveBindingResult(
                status=UNAVAILABLE,
                confidence="none",
                selected=None,
                candidates=tuple(reports),
                runtime=runtime,
                career=career,
                reasons=("发现的文件都不是可加载存档（滚动备份/空文件/无法读取）",),
                previous_logical_key=self.previous_logical_key,
                matched_at=matched_at,
            )

        # STALE：同一路径的内容已变化，旧身份不能继续使用。
        if self.previous_path and self.previous_sha256:
            same_path = [
                item
                for item in viable
                if str(item.candidate.path).lower() == self.previous_path.lower()
            ]
            if same_path and same_path[0].save_identity.file.sha256:
                current_hash = same_path[0].save_identity.file.sha256
                if current_hash != self.previous_sha256:
                    return SaveBindingResult(
                        status=STALE,
                        confidence="low",
                        selected=same_path[0],
                        candidates=tuple(reports),
                        runtime=runtime,
                        career=career,
                        reasons=(
                            "同一路径的存档内容已变化（游戏保存或另存），旧身份过期，必须重新匹配",
                        ),
                        previous_logical_key=self.previous_logical_key,
                        stale_reason="content_changed",
                        matched_at=matched_at,
                    )

        if runtime.available and runtime.evidence_count > 0:
            ranked = sorted(viable, key=lambda item: (item.score, item.independent_matches), reverse=True)
            best = ranked[0]
            second = ranked[1] if len(ranked) > 1 else None
            strong = [
                item
                for item in viable
                if item.score >= VERIFIED_SCORE_THRESHOLD
                and item.independent_matches >= MIN_INDEPENDENT_MATCHES
                and item.conflicts == 0
            ]
            if len(strong) == 1 and (second is None or best.score - second.score >= 0.15):
                reasons.append(
                    "运行时证据与候选存档在多个独立字段上一致（{} 项），且无冲突".format(
                        best.independent_matches
                    )
                )
                return SaveBindingResult(
                    status=VERIFIED,
                    confidence="high",
                    selected=best,
                    candidates=tuple(reports),
                    runtime=runtime,
                    career=career,
                    reasons=tuple(reasons),
                    previous_logical_key=self.previous_logical_key,
                    matched_at=matched_at,
                )
            if len(strong) > 1:
                reasons.append("多个候选存档都与运行时证据一致，无法唯一确定")
                return SaveBindingResult(
                    status=AMBIGUOUS,
                    confidence="low",
                    selected=None,
                    candidates=tuple(reports),
                    runtime=runtime,
                    career=career,
                    reasons=tuple(reasons),
                    previous_logical_key=self.previous_logical_key,
                    matched_at=matched_at,
                )
            if best.conflicts > 0 and best.score < 0.3:
                reasons.append("所有候选都与运行时字段矛盾（例如俱乐部/经理/日期不符）")
                return SaveBindingResult(
                    status=MISMATCHED,
                    confidence="low",
                    selected=None,
                    candidates=tuple(reports),
                    runtime=runtime,
                    career=career,
                    reasons=tuple(reasons),
                    previous_logical_key=self.previous_logical_key,
                    matched_at=matched_at,
                )
            reasons.append("运行时证据不足，无法唯一确定当前存档")
            return SaveBindingResult(
                status=MATCHING if best.score > 0 else AMBIGUOUS,
                confidence="low",
                selected=None,
                candidates=tuple(reports),
                runtime=runtime,
                career=career,
                reasons=tuple(reasons),
                previous_logical_key=self.previous_logical_key,
                matched_at=matched_at,
            )

        # 没有运行时证据：只有“唯一可加载 + 可读内部元数据”才允许 VERIFIED。
        if len(viable) == 1:
            only = viable[0]
            if (
                self.allow_single_candidate_verified
                and only.save_identity.strength in {"strong", "medium"}
                and only.candidate.metadata_status == "ok"
            ):
                reasons.append(
                    "只有一个可加载存档，且内部元数据可读；任何已载入存档都只能是它"
                )
                return SaveBindingResult(
                    status=VERIFIED,
                    confidence="medium",
                    selected=only,
                    candidates=tuple(reports),
                    runtime=runtime,
                    career=career,
                    reasons=tuple(reasons),
                    previous_logical_key=self.previous_logical_key,
                    matched_at=matched_at,
                )
            reasons.append("只有一个可加载存档，但内部元数据不可读；只能标记为已发现")
            return SaveBindingResult(
                status=DISCOVERED,
                confidence="low",
                selected=only,
                candidates=tuple(reports),
                runtime=runtime,
                career=career,
                reasons=tuple(reasons),
                previous_logical_key=self.previous_logical_key,
                matched_at=matched_at,
            )

        reasons.append(
            "发现 {} 个可加载存档，但没有运行时证据；不能仅凭修改时间或文件名选择当前存档".format(
                len(viable)
            )
        )
        return SaveBindingResult(
            status=AMBIGUOUS,
            confidence="low",
            selected=None,
            candidates=tuple(reports),
            runtime=runtime,
            career=career,
            reasons=tuple(reasons),
            previous_logical_key=self.previous_logical_key,
            matched_at=matched_at,
        )


def resolve_save_scope(binding: SaveBindingResult) -> dict[str, str | None]:
    """把四层身份拆成可用于数据库隔离的作用域键。

    * ``logical_key`` 决定“是不是同一个存档”（A→B→A 必须回到 A）；
    * ``file_key`` 只是文件内容版本，不用于跨时间等同；
    * ``runtime_key`` / ``career_key`` 描述会话与任职上下文，不参与事实表归属。
    """
    selected = binding.selected
    if selected is None:
        return {
            "logical_key": None,
            "file_key": None,
            "runtime_key": None,
            "career_key": binding.career.career_key,
        }
    runtime = binding.runtime
    runtime_basis = "{}|{}|{}|{}".format(
        runtime.process_id or "",
        runtime.process_started_at.isoformat() if runtime.process_started_at else "",
        runtime.manager_uid or _norm_name(runtime.manager_name),
        runtime.club_uid or _norm_name(runtime.club_name),
    )
    return {
        "logical_key": selected.save_identity.logical_key,
        "file_key": selected.save_identity.file.file_key,
        "runtime_key": _sha256(runtime_basis)[:32],
        "career_key": binding.career.career_key,
    }


def summarize_binding(binding: SaveBindingResult) -> dict[str, Any]:
    """给 UI/报告使用的简短摘要；明确区分“已确认”与“仅只读研究”。"""
    selected = binding.selected
    return {
        "status": binding.status,
        "confidence": binding.confidence,
        "save_name": selected.save_identity.save_name if selected else None,
        "file_name": selected.candidate.path.name if selected else None,
        "game_date": selected.save_identity.game_date if selected else None,
        "game_build": selected.save_identity.build if selected else None,
        "manager_name": binding.runtime.manager_name,
        "club_name": binding.runtime.club_name,
        "can_auto_write": binding.can_auto_write,
        "can_read_only": binding.can_read_only,
        "write_blockers": list(binding.write_blockers),
        "candidate_count": len([item for item in binding.candidates if not item.excluded]),
        "reasons": list(binding.reasons),
    }


__all__ = [
    "AMBIGUOUS",
    "CandidateMatch",
    "DISCOVERED",
    "FileIdentity",
    "IDENTITY_STATUSES",
    "MATCHING",
    "MISMATCHED",
    "ManagerCareerIdentity",
    "MatchEvidence",
    "READ_ONLY_STATUSES",
    "RuntimeSaveMatcher",
    "RuntimeSessionIdentity",
    "STALE",
    "SaveBindingResult",
    "SaveIdentity",
    "UNAVAILABLE",
    "VERIFIED",
    "WRITABLE_STATUSES",
    "file_identity",
    "match_candidate",
    "resolve_save_scope",
    "save_identity",
    "summarize_binding",
]
