"""俱乐部合同行为画像（V4.5.1，AI 学习安全层）。

分层规则（任务书 7.3）：

* ``REAL_FACT``：数据库里可追溯的原始事实（合同事件/证据）；
* ``OBSERVED_FACT``：从真实快照观察到、但未经独立来源验证的合同字段；
* ``DERIVED``：由事实聚合得到的统计量（合同长度分布、平均签约年龄、工资区间等）；
* ``INFERRED``：模型推断（例如“该俱乐部偏好短约”），不得写回事实库；
* ``PREDICTED``：预测，本模块不产生；
* ``UNKNOWN``：样本不足或字段缺失。

合同工资只用于“工资区间”这一合同事实的聚合，**禁止**用于推断转会费。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable, Mapping

REAL_FACT = "REAL_FACT"
OBSERVED_FACT = "OBSERVED_FACT"
DERIVED = "DERIVED"
INFERRED = "INFERRED"
PREDICTED = "PREDICTED"
UNKNOWN = "UNKNOWN"

FACT_LAYERS = frozenset({REAL_FACT, OBSERVED_FACT})
DERIVATION_LAYERS = frozenset({DERIVED, INFERRED, PREDICTED})

#: 允许进入学习的合同事件验证状态。NOT_VERIFIED 只能计数，不能进入画像。
LEARNABLE_STATUSES = frozenset({"VERIFIED", "PARTIALLY_VERIFIED"})


def _value(event: Any, name: str, default: Any = None) -> Any:
    if isinstance(event, Mapping):
        return event.get(name, default)
    return getattr(event, name, default)


def _event_type(event: Any) -> str:
    value = _value(event, "event_type", "")
    return getattr(value, "value", value) or ""


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


@dataclass(frozen=True)
class ClubContractProfile:
    """一个俱乐部的合同行为画像。每个结论都带分层标签。"""

    club_uid: str
    club_name: str | None
    events_considered: int
    events_excluded: int
    contract_length_years: dict[str, int]
    signing_age_bands: dict[str, int]
    wage_bands: dict[str, int]
    renewal_rate: float | None
    loan_rate: float | None
    termination_rate: float | None
    future_contract_rate: float | None
    squad_turnover: int
    areas: dict[str, str]
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "club_uid": self.club_uid,
            "club_name": self.club_name,
            "events_considered": self.events_considered,
            "events_excluded": self.events_excluded,
            "contract_length_years": self.contract_length_years,
            "signing_age_bands": self.signing_age_bands,
            "wage_bands": self.wage_bands,
            "renewal_rate": self.renewal_rate,
            "loan_rate": self.loan_rate,
            "termination_rate": self.termination_rate,
            "future_contract_rate": self.future_contract_rate,
            "squad_turnover": self.squad_turnover,
            "areas": self.areas,
            "notes": list(self.notes),
            "layer_legend": {
                "counts": DERIVED,
                "rates": DERIVED,
                "preference_statement": INFERRED,
                "wage_and_fee": "工资仅用于工资区间；禁止推导转会费",
            },
        }


def _band(age: int) -> str:
    if age < 21:
        return "U21"
    if age < 24:
        return "21-23"
    if age < 28:
        return "24-27"
    if age < 32:
        return "28-31"
    return "32+"


def _wage_band(wage: float) -> str:
    if wage <= 0:
        return "unknown"
    for ceiling, label in ((1_000, "<=1k"), (5_000, "1k-5k"), (20_000, "5k-20k"), (50_000, "20k-50k")):
        if wage <= ceiling:
            return label
    return ">50k"


def build_club_profiles(
    events: Iterable[Any],
    *,
    player_birth_dates: Mapping[str, date] | None = None,
) -> dict[str, ClubContractProfile]:
    """从合同事件聚合俱乐部画像。

    只接受 ``VERIFIED`` / ``PARTIALLY_VERIFIED`` 的事件；``NOT_VERIFIED`` 只计入
    ``events_excluded``。所有比率都附带分母大小，样本不足时返回 ``None`` 并标记 UNKNOWN。
    """
    birth_dates = {str(key): value for key, value in (player_birth_dates or {}).items()}
    grouped: dict[str, list[Any]] = {}
    excluded: Counter[str] = Counter()
    for event in events:
        club_uid = _value(event, "to_club_uid") or _value(event, "from_club_uid")
        if not club_uid:
            continue
        key = str(club_uid)
        status = str(_value(event, "verification_status", ""))
        if status not in LEARNABLE_STATUSES:
            excluded[key] += 1
            continue
        grouped.setdefault(key, []).append(event)

    profiles: dict[str, ClubContractProfile] = {}
    for club_uid, club_events in grouped.items():
        lengths: Counter[str] = Counter()
        ages: Counter[str] = Counter()
        wages: Counter[str] = Counter()
        renewals = loans = terminations = future = 0
        players: set[str] = set()
        for event in club_events:
            event_type = _event_type(event)
            player_uid = str(_value(event, "player_uid") or "")
            if player_uid:
                players.add(player_uid)
            start = _as_date(_value(event, "contract_start"))
            end = _as_date(_value(event, "contract_end"))
            if start and end and end >= start:
                years = round((end - start).days / 365.25)
                lengths[str(max(0, min(years, 10)))] += 1
            birth = birth_dates.get(player_uid)
            if birth and start:
                ages[_band(max(0, start.year - birth.year))] += 1
            wage = _value(event, "wage")
            if wage is not None:
                wages[_wage_band(float(wage))] += 1
            if event_type == "CONTRACT_RENEWED":
                renewals += 1
            elif event_type in {"LOAN_STARTED", "LOAN_ENDED", "LOAN_EXTENDED"}:
                loans += 1
            elif event_type == "CONTRACT_TERMINATED":
                terminations += 1
            elif event_type == "PRE_CONTRACT_SIGNED":
                future += 1

        total = len(club_events)
        minimum_sample = 20
        rates_available = total >= minimum_sample
        notes: list[str] = []
        if not rates_available:
            notes.append(f"样本 {total} 条，少于 {minimum_sample} 条；比率标记为 UNKNOWN，不做偏好推断")

        def rate(value: int) -> float | None:
            return round(value / total, 4) if rates_available and total else None

        renewal_rate = rate(renewals)
        loan_rate = rate(loans)
        termination_rate = rate(terminations)
        future_rate = rate(future)

        areas = {
            "contract_length": DERIVED if lengths else UNKNOWN,
            "signing_age": DERIVED if ages else UNKNOWN,
            "wage_range": DERIVED if wages else UNKNOWN,
            "renewal_preference": DERIVED if renewal_rate is not None else UNKNOWN,
            "loan_preference": DERIVED if loan_rate is not None else UNKNOWN,
            "termination_pattern": DERIVED if termination_rate is not None else UNKNOWN,
            "future_contracts": DERIVED if future_rate is not None else UNKNOWN,
            "transfer_fee": "NOT_INFERRED",
        }
        profiles[club_uid] = ClubContractProfile(
            club_uid=club_uid,
            club_name=_value(club_events[0], "to_club_name") or _value(club_events[0], "from_club_name"),
            events_considered=total,
            events_excluded=excluded.get(club_uid, 0),
            contract_length_years=dict(sorted(lengths.items(), key=lambda item: item[0])),
            signing_age_bands=dict(sorted(ages.items())),
            wage_bands=dict(sorted(wages.items())),
            renewal_rate=renewal_rate,
            loan_rate=loan_rate,
            termination_rate=termination_rate,
            future_contract_rate=future_rate,
            squad_turnover=len(players),
            areas=areas,
            notes=tuple(notes),
        )
    return profiles


def assert_not_fact_layer(layer: str) -> None:
    """AI 推断/预测层不得写入真实事实库；写入前调用此守卫。"""
    if layer in DERIVATION_LAYERS:
        raise ValueError(f"{layer} 层结果不得写入真实事实库，只能作为分析附加值返回")


__all__ = [
    "ClubContractProfile",
    "DERIVED",
    "DERIVATION_LAYERS",
    "FACT_LAYERS",
    "INFERRED",
    "LEARNABLE_STATUSES",
    "OBSERVED_FACT",
    "PREDICTED",
    "REAL_FACT",
    "UNKNOWN",
    "assert_not_fact_layer",
    "build_club_profiles",
]
