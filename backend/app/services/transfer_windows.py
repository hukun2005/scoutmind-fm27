"""V4.4.6 转会窗口与全球市场覆盖。

规则：

* 窗口起止只能由**可信**游戏日期推导；``trusted_date()`` 为 None 时窗口日期保持 NULL，
  覆盖状态为 UNKNOWN，绝不用电脑系统日期假装是游戏内赛季。
* 窗口长度按国家/联赛参考策略推导（英超、西甲、意甲、德甲、法甲、中超等），并相对
  游戏日期标记 ``HISTORICAL`` / ``OPEN`` / ``UPCOMING``；没有匹配策略时明确标记为
  ``default_reference``，不把参考区间当成真实官方公告。
* 覆盖只统计已导入/已读取的真实交易，并按证据状态分开统计；CSV/JSON 导入不能增加
  自动采集覆盖率，``COMPLETED`` 只能来自有明确分母的真实来源。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Club, GlobalMarketCoverage, Transfer, TransferWindow
from ..utils import utcnow
from . import game_clock, market_coverage

WINDOW_SUMMER = "SUMMER"
WINDOW_WINTER = "WINTER"
WINDOW_UNKNOWN = "UNKNOWN"

WINDOW_HISTORICAL = "HISTORICAL"
WINDOW_OPEN = "OPEN"
WINDOW_UPCOMING = "UPCOMING"
WINDOW_DATE_UNKNOWN = "UNKNOWN"

COVERAGE_NOT_SCANNED = "NOT_SCANNED"
COVERAGE_SCANNING = "SCANNING"
COVERAGE_PARTIAL = "PARTIAL"
COVERAGE_COMPLETED = "COMPLETED"
COVERAGE_BLOCKED = "BLOCKED"
COVERAGE_UNSUPPORTED = "UNSUPPORTED"

SOURCE_DERIVED = "derived_game_date"
SOURCE_UNKNOWN = "unknown_no_trusted_date"
SOURCE_REFERENCE_POLICY = "reference_policy"
SOURCE_DEFAULT_REFERENCE = "default_reference"

#: 统一窗口选择规则版本；窗口日期规则变更时递增，便于追溯历史选择结果。
SELECTION_RULE_VERSION = "window-selection-1"

#: 明确区分“日期不可信”和“该国家/联赛没有窗口规则”，不再统一塞进 UNKNOWN。
DATE_UNVERIFIED = "DATE_UNVERIFIED"
WINDOW_RULE_UNKNOWN = "WINDOW_RULE_UNKNOWN"
SELECTION_SELECTED = "SELECTED"
SELECTION_COMPLETED = "COMPLETED"

# 参考区间：只用于把真实交易归入大致窗口，不代表官方公告日期。
# 结构为 (开始月, 开始日, 结束月, 结束日)，月份相对赛季起始年。
#: FM27 国家数据库 ID → 窗口策略国家。仅登记真实存档中已由具名俱乐部核对的 ID；
#: 其他国家保持 UNKNOWN，不按 ID 猜测。
NATION_ID_TO_COUNTRY = {
    139: "England",      # 埃弗顿足球俱乐部
    143: "France",       # 巴黎圣日耳曼足球俱乐部
    145: "Germany",      # 拜仁慕尼黑 / 多特蒙德
    150: "Italy",        # 尤文图斯
    158: "Netherlands",  # 阿贾克斯
    162: "Portugal",     # 波尔图 / 本菲卡
    170: "Spain",        # 皇家马德里 / 巴塞罗那
}


def country_for_nation_id(nation_id: int | None) -> str | None:
    return NATION_ID_TO_COUNTRY.get(int(nation_id)) if nation_id is not None else None


_REFERENCE_POLICIES: tuple[tuple[str, str, tuple[int, int, int, int], tuple[int, int, int, int]], ...] = (
    ("ENG", "England", (6, 14, 9, 1), (1, 1, 2, 2)),
    ("ESP", "Spain", (7, 1, 9, 1), (1, 2, 2, 2)),
    ("ITA", "Italy", (7, 1, 9, 1), (1, 2, 2, 2)),
    ("GER", "Germany", (7, 1, 9, 1), (1, 1, 2, 2)),
    ("FRA", "France", (6, 10, 9, 1), (1, 1, 2, 2)),
    ("NED", "Netherlands", (6, 10, 9, 1), (1, 1, 2, 2)),
    ("POR", "Portugal", (7, 1, 9, 1), (1, 2, 2, 2)),
    ("TUR", "Turkey", (6, 20, 9, 12), (1, 10, 2, 8)),
    ("CHN", "China", (6, 20, 7, 31), (1, 1, 2, 28)),
)
_DEFAULT_POLICY = ((6, 1, 9, 1), (1, 1, 2, 1))

_COUNTRY_ALIASES = {
    "eng": "ENG",
    "england": "ENG",
    "英格兰": "ENG",
    "esp": "ESP",
    "spain": "ESP",
    "西班牙": "ESP",
    "ita": "ITA",
    "italy": "ITA",
    "意大利": "ITA",
    "ger": "GER",
    "germany": "GER",
    "德国": "GER",
    "fra": "FRA",
    "france": "FRA",
    "法国": "FRA",
    "ned": "NED",
    "netherlands": "NED",
    "荷兰": "NED",
    "por": "POR",
    "portugal": "POR",
    "葡萄牙": "POR",
    "tur": "TUR",
    "turkey": "TUR",
    "土耳其": "TUR",
    "chn": "CHN",
    "china": "CHN",
    "中国": "CHN",
}


@dataclass(frozen=True)
class WindowSpec:
    season_id: str
    window_type: str
    start_date: date | None
    end_date: date | None
    source: str
    status: str = WINDOW_DATE_UNKNOWN
    policy_key: str = "default"
    country: str | None = None
    league: str | None = None


def season_for_date(value: date) -> str:
    """足球赛季标签：7 月起算新赛季，例如 2026-08-01 → ``2026/27``。"""
    start = value.year if value.month >= 7 else value.year - 1
    return f"{start}/{str(start + 1)[-2:]}"


def _season_bounds(season_id: str) -> tuple[int, int] | None:
    digits = "".join(ch for ch in season_id[:4] if ch.isdigit())
    if not digits:
        return None
    start = int(digits)
    return start, start + 1


def _policy_key(country: str | None, league: str | None) -> str:
    normalized = _COUNTRY_ALIASES.get((country or "").strip().lower())
    if normalized:
        return normalized
    league_text = (league or "").strip().lower()
    if league_text:
        for key, _label, _summer, _winter in _REFERENCE_POLICIES:
            if key.lower() in league_text:
                return key
    return "default"


def _policy_dates(key: str, window_type: str) -> tuple[tuple[int, int, int, int], bool]:
    for policy_key, _label, summer, winter in _REFERENCE_POLICIES:
        if policy_key == key:
            return (summer if window_type == WINDOW_SUMMER else winter), True
    return (_DEFAULT_POLICY[0] if window_type == WINDOW_SUMMER else _DEFAULT_POLICY[1]), False


def _window_dates(
    season_id: str, window_type: str, policy_key: str = "default"
) -> tuple[date | None, date | None]:
    bounds = _season_bounds(season_id)
    if bounds is None:
        return None, None
    start_year, _end_year = bounds
    (start_month, start_day, end_month, end_day), _known = _policy_dates(policy_key, window_type)
    # 冬窗发生在赛季第二年 1-2 月，必须与 ``season_for_date()`` 的赛季口径一致；
    # 否则 2026/27 赛季冬窗会被标成 2027/28（2027-01 的 season_for_date 是 2026/27）。
    year = start_year + 1 if window_type == WINDOW_WINTER else start_year
    try:
        return (
            date(year, start_month, start_day),
            date(year, end_month, end_day),
        )
    except ValueError:  # 策略数据错误时宁可返回未知，也不编造
        return None, None


def classify_window(start_date: date | None, end_date: date | None, game_date: date | None) -> str:
    """窗口相对游戏日期的状态；日期不可信时返回 UNKNOWN。"""
    if game_date is None or start_date is None or end_date is None:
        return WINDOW_DATE_UNKNOWN
    if game_date > end_date:
        return WINDOW_HISTORICAL
    if game_date < start_date:
        return WINDOW_UPCOMING
    return WINDOW_OPEN


def _candidates(
    game_date: date, window_type: str, policy_key: str
) -> list[tuple[str, date, date]]:
    current_start = game_date.year if game_date.month >= 7 else game_date.year - 1
    rows: list[tuple[str, date, date]] = []
    for offset in (-2, -1, 0, 1, 2):
        season_start = current_start + offset
        season_id = f"{season_start}/{str(season_start + 1)[-2:]}"
        start, end = _window_dates(season_id, window_type, policy_key)
        if start is not None and end is not None:
            rows.append((season_id, start, end))
    return rows


def derive_recent_windows(
    game_date: date | None,
    *,
    country: str | None = None,
    league: str | None = None,
    include_open: bool = True,
) -> list[WindowSpec]:
    """返回最近一个夏窗与最近一个冬窗。

    ``include_open=True`` 时，若游戏日期正处在窗口内则返回当前窗口；否则返回**最近一个
    已经结束**的窗口（不用未来窗口冒充「最近一个已结束窗口」）。
    日期不可信时返回 UNKNOWN 规格。
    """
    if game_date is None:
        return [
            WindowSpec("UNKNOWN", WINDOW_SUMMER, None, None, SOURCE_UNKNOWN),
            WindowSpec("UNKNOWN", WINDOW_WINTER, None, None, SOURCE_UNKNOWN),
        ]

    policy_key = _policy_key(country, league)
    # 未匹配到国家/联赛策略时，默认区间只是“全球参考”，不能冒充该存档的真实窗口。
    # 任务书要求不完整范围明确 UNKNOWN；因此这里不填入任何猜测日期。
    if policy_key == "default":
        return [
            WindowSpec(
                "UNKNOWN",
                window_type,
                None,
                None,
                SOURCE_DEFAULT_REFERENCE,
                WINDOW_DATE_UNKNOWN,
                policy_key,
                country,
                league,
            )
            for window_type in (WINDOW_SUMMER, WINDOW_WINTER)
        ]

    source = SOURCE_REFERENCE_POLICY

    specs: list[WindowSpec] = []
    for window_type in (WINDOW_SUMMER, WINDOW_WINTER):
        candidates = _candidates(game_date, window_type, policy_key)
        completed = [row for row in candidates if row[2] < game_date]
        open_rows = [row for row in candidates if row[1] <= game_date <= row[2]]
        chosen = open_rows[-1] if include_open and open_rows else (completed[-1] if completed else None)
        if chosen is None:
            specs.append(
                WindowSpec(
                    "UNKNOWN",
                    window_type,
                    None,
                    None,
                    source,
                    WINDOW_DATE_UNKNOWN,
                    policy_key,
                    country,
                    league,
                )
            )
            continue
        season_id, start, end = chosen
        specs.append(
            WindowSpec(
                season_id,
                window_type,
                start,
                end,
                source,
                classify_window(start, end, game_date),
                policy_key,
                country,
                league,
            )
        )
    return specs


@dataclass(frozen=True)
class WindowSelection:
    """一个窗口类型的独立选择结果。

    ``status`` 只使用 ``DATE_UNVERIFIED`` / ``WINDOW_RULE_UNKNOWN`` / ``SELECTED``，
    不把“没有可信日期”和“缺少联赛规则”混为一谈，也不返回未来或开放窗口。
    """

    window_type: str
    status: str
    spec: WindowSpec | None = None
    reason: str | None = None
    country_id: int | None = None
    league_id: str | None = None

    def payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "window_type": self.window_type,
            "status": self.status,
            "reason": self.reason,
            "country_id": self.country_id,
            "league_id": self.league_id,
        }
        if self.spec is not None:
            payload.update(
                {
                    "season_id": self.spec.season_id,
                    "start_date": self.spec.start_date.isoformat() if self.spec.start_date else None,
                    "end_date": self.spec.end_date.isoformat() if self.spec.end_date else None,
                    "completion_status": SELECTION_COMPLETED,
                    "country": self.spec.country,
                    "league": self.spec.league,
                    "source": self.spec.source,
                    "policy_key": self.spec.policy_key,
                }
            )
        return payload


def window_rule_known(country: str | None, league: str | None) -> bool:
    """该国家/联赛是否有可用的窗口日期规则。"""
    return _policy_key(country, league) != "default"


def select_historical_windows(
    save_id: int,
    verified_game_date: date | None,
    *,
    country_id: int | None = None,
    league_id: int | str | None = None,
    country: str | None = None,
    league: str | None = None,
) -> dict[str, object]:
    """统一的历史窗口选择服务。

    只返回“已经结束”的最近一个夏窗与最近一个冬窗，两者独立计算：
    - 游戏日期不可信 → 两个窗口均为 ``DATE_UNVERIFIED``，不生成任何日期；
    - 国家/联赛无规则 → 两个窗口均为 ``WINDOW_RULE_UNKNOWN``，不猜默认区间；
    - 窗口结束日等于游戏日期时仍视为开放（沿用既有窗口语义），不选入初始学习。
    """
    resolved_country = country or country_for_nation_id(country_id)
    resolved_league = league or (str(league_id) if league_id is not None else None)
    base: dict[str, object] = {
        "save_id": save_id,
        "verified_game_date": verified_game_date.isoformat() if verified_game_date else None,
        "country_id": country_id,
        "league_id": resolved_league,
        "selection_timestamp": utcnow().isoformat(),
        "selection_rule_version": SELECTION_RULE_VERSION,
        "country": resolved_country,
        "league": resolved_league,
    }

    def empty_selection(window_type: str, status: str, reason: str) -> WindowSelection:
        return WindowSelection(
            window_type=window_type,
            status=status,
            reason=reason,
            country_id=country_id,
            league_id=resolved_league,
        )

    if verified_game_date is None:
        summer = empty_selection(WINDOW_SUMMER, DATE_UNVERIFIED, "当前存档没有可信游戏日期")
        winter = empty_selection(WINDOW_WINTER, DATE_UNVERIFIED, "当前存档没有可信游戏日期")
        return {
            **base,
            "evidence_source": SOURCE_UNKNOWN,
            "status": DATE_UNVERIFIED,
            "latest_completed_summer_window": None,
            "latest_completed_winter_window": None,
            "summer": summer.payload(),
            "winter": winter.payload(),
        }

    policy_key = _policy_key(resolved_country, resolved_league)
    if policy_key == "default":
        summer = empty_selection(WINDOW_SUMMER, WINDOW_RULE_UNKNOWN, "该国家/联赛没有可验证的窗口日期规则")
        winter = empty_selection(WINDOW_WINTER, WINDOW_RULE_UNKNOWN, "该国家/联赛没有可验证的窗口日期规则")
        return {
            **base,
            "evidence_source": SOURCE_DEFAULT_REFERENCE,
            "status": WINDOW_RULE_UNKNOWN,
            "latest_completed_summer_window": None,
            "latest_completed_winter_window": None,
            "summer": summer.payload(),
            "winter": winter.payload(),
        }

    def choose(window_type: str) -> WindowSelection:
        candidates = _candidates(verified_game_date, window_type, policy_key)
        # 只有“结束日严格早于游戏日期”才算已经结束；结束日当天仍属于开放窗口。
        completed = [row for row in candidates if row[2] < verified_game_date]
        if not completed:
            return empty_selection(window_type, WINDOW_RULE_UNKNOWN, "没有可用的已结束窗口样本")
        season_id, start, end = completed[-1]
        spec = WindowSpec(
            season_id,
            window_type,
            start,
            end,
            SOURCE_REFERENCE_POLICY,
            classify_window(start, end, verified_game_date),
            policy_key,
            resolved_country,
            resolved_league,
        )
        return WindowSelection(
            window_type=window_type,
            status=SELECTION_SELECTED,
            spec=spec,
            country_id=country_id,
            league_id=resolved_league,
        )

    summer = choose(WINDOW_SUMMER)
    winter = choose(WINDOW_WINTER)
    both_selected = summer.status == SELECTION_SELECTED and winter.status == SELECTION_SELECTED
    return {
        **base,
        "evidence_source": SOURCE_REFERENCE_POLICY,
        "status": SELECTION_SELECTED if both_selected else WINDOW_RULE_UNKNOWN,
        "latest_completed_summer_window": summer.payload() if summer.spec else None,
        "latest_completed_winter_window": winter.payload() if winter.spec else None,
        "summer": summer.payload(),
        "winter": winter.payload(),
    }


def window_policies() -> list[dict[str, object]]:
    """当前内置的国家/联赛窗口参考策略（供前端与文档核对）。"""
    rows: list[dict[str, object]] = []
    for key, label, summer, winter in _REFERENCE_POLICIES:
        rows.append(
            {
                "key": key,
                "label": label,
                "summer": list(summer),
                "winter": list(winter),
                "source": SOURCE_REFERENCE_POLICY,
            }
        )
    rows.append(
        {
            "key": "default",
            "label": "未匹配国家/联赛",
            "summer": list(_DEFAULT_POLICY[0]),
            "winter": list(_DEFAULT_POLICY[1]),
            "source": SOURCE_DEFAULT_REFERENCE,
        }
    )
    return rows


def resolve_club_scope(session: Session, save_id: int) -> tuple[str | None, str | None]:
    """当前经理俱乐部所在国家/联赛；未知时返回 (None, None)。"""
    from . import manager_career

    spell = manager_career.current_spell(session, save_id) or {}
    club_id = spell.get("club_id")
    if not club_id:
        return None, None
    club = session.get(Club, int(club_id))
    if club is None:
        return None, None
    return club.nation, club.league


def ensure_windows(
    session: Session,
    save_id: int,
    game_date: date | None,
    *,
    country: str | None = None,
    league: str | None = None,
    include_open: bool = True,
    trusted_game_date: bool | None = None,
) -> list[TransferWindow]:
    """按可信游戏日期创建/更新最近两个窗口，返回它们。

    ``trusted_game_date`` 用于调用方已经持有**独立可信来源**的场景（例如只读存档
    ``fmsave`` 直接读到的游戏日期）。``None`` 时沿用 ``game_clock`` 的可信判定；
    只有显式 ``True`` 才允许把调用方日期写入窗口，避免未验证日期污染。
    """
    clock = game_clock.resolve(session, save_id)
    if trusted_game_date is True:
        effective_date = game_date
        trust_label = game_clock.GameDateTrust.SAVE_VERIFIED_GAME_DATE.value
    elif trusted_game_date is False:
        effective_date = None
        trust_label = game_clock.GameDateTrust.UNKNOWN.value
    else:
        effective_date = game_date if clock.is_verified else None
        trust_label = clock.trust.value
    if effective_date is not None and (country is None and league is None):
        country, league = resolve_club_scope(session, save_id)
    windows: list[TransferWindow] = []
    specs = derive_recent_windows(
        effective_date, country=country, league=league, include_open=include_open
    )
    for spec in specs:
        window = session.scalar(
            select(TransferWindow).where(
                TransferWindow.fm_save_id == save_id,
                TransferWindow.season_id == spec.season_id,
                TransferWindow.window_type == spec.window_type,
            )
        )
        if window is None and spec.start_date is not None:
            # 兼容旧数据：历史版本把冬窗赛季标签记到了赛季起始年。重跑时按同一日期
            # 区间修正标签，而不是再建一条重复窗口。
            window = session.scalar(
                select(TransferWindow).where(
                    TransferWindow.fm_save_id == save_id,
                    TransferWindow.window_type == spec.window_type,
                    TransferWindow.start_date == spec.start_date,
                    TransferWindow.end_date == spec.end_date,
                    TransferWindow.season_id != spec.season_id,
                )
            )
            if window is not None:
                # 上面的查询已证明目标 (season_id, window_type) 没有被占用。
                window.season_id = spec.season_id
        if window is None:
            window = TransferWindow(
                fm_save_id=save_id,
                season_id=spec.season_id,
                window_type=spec.window_type,
            )
            session.add(window)
        if spec.start_date is None:
            window.start_date = None
            window.end_date = None
            window.coverage_status = "UNKNOWN"
        else:
            window.start_date = spec.start_date
            window.end_date = spec.end_date
        window.source = spec.source
        window.anchor_game_date = effective_date
        window.evidence_json = (
            f'{{"game_date": "{effective_date.isoformat()}", "trust": "{trust_label}", '
            f'"window_status": "{spec.status}", "policy": "{spec.policy_key}", '
            f'"country": "{country or ""}", "league": "{league or ""}"}}'
            if effective_date
            else f'{{"game_date": null, "trust": "{trust_label}", '
            f'"window_status": "{spec.status}", "reason": "no verified game date"}}'
        )
        windows.append(window)
    session.flush()
    return windows


def ensure_learning_windows(
    session: Session,
    save_id: int,
    game_date: date | None,
    *,
    country: str | None = None,
    league: str | None = None,
    trusted_game_date: bool | None = None,
) -> list[TransferWindow]:
    """历史初始窗口 + 当前开放窗口，三者同时存在。

    当游戏日期处在夏窗内时，``ensure_windows(include_open=True)`` 会用当前夏窗替换
    最近已结束夏窗。初始学习必须保留历史夏窗，同时增量学习需要当前夏窗，因此这里
    合并两组结果：历史夏/冬窗 + 当前开放窗口（按 id 去重）。
    """
    historical = ensure_windows(
        session,
        save_id,
        game_date,
        country=country,
        league=league,
        include_open=False,
        trusted_game_date=trusted_game_date,
    )
    current = ensure_windows(
        session,
        save_id,
        game_date,
        country=country,
        league=league,
        include_open=True,
        trusted_game_date=trusted_game_date,
    )
    merged: dict[int, TransferWindow] = {}
    for window in [*historical, *current]:
        merged[window.id] = window
    return list(merged.values())


def _window_condition(window: TransferWindow):
    """窗口内交易的筛选条件：优先日期区间，其次赛季。"""
    if window.start_date and window.end_date:
        return Transfer.transfer_date.between(window.start_date, window.end_date)
    if window.season_id != "UNKNOWN":
        return Transfer.season == window.season_id
    return None


def _in_window_month(window: TransferWindow, value: date | None) -> bool:
    if value is None or window.start_date or window.season_id == "UNKNOWN":
        return True
    if window.window_type == WINDOW_SUMMER:
        return value.month in {6, 7, 8, 9}
    if window.window_type == WINDOW_WINTER:
        return value.month in {1, 2}
    return True


def window_transfer_counts(session: Session, save_id: int, window: TransferWindow) -> dict[str, int]:
    """窗口内交易按证据状态统计；导入不会提升任何自动覆盖指标。"""
    condition = _window_condition(window)
    stats = market_coverage.breakdown(session, save_id, condition)
    # 日期区间已经由 SQL 过滤；没有可信日期时才退化为按月份粗筛。
    if window.start_date is None:
        stmt = select(Transfer).where(Transfer.fm_save_id == save_id)
        if condition is not None:
            stmt = stmt.where(condition)
        rows = [row for row in session.scalars(stmt).all() if _in_window_month(window, row.transfer_date)]
        stats = _breakdown_from_rows(session, rows)
    payload = stats.payload()
    return {key: int(value) for key, value in payload.items() if isinstance(value, int)}


def _breakdown_from_rows(session: Session, rows: list[Transfer]) -> market_coverage.CoverageBreakdown:
    return market_coverage.breakdown_from_rows(session, rows)


def recompute_coverage(session: Session, save_id: int, window: TransferWindow) -> dict[str, object]:
    """按国家/联赛/俱乐部聚合覆盖；不能推断的维度保持 PARTIAL。"""
    counts = window_transfer_counts(session, save_id, window)
    condition = _window_condition(window)
    stmt = (
        select(Club.nation, Club.league, Transfer.to_club_id, func.count())
        .outerjoin(Club, Club.id == Transfer.to_club_id)
        .where(Transfer.fm_save_id == save_id)
        .group_by(Club.nation, Club.league, Transfer.to_club_id)
    )
    if condition is not None:
        stmt = stmt.where(condition)
    groups = session.execute(stmt).all()

    now = utcnow()
    touched = 0
    for nation, league, club_id, group_count in groups:
        scope_key = f"{window.id}|{nation or '-'}|{league or '-'}|{club_id or '-'}"
        row = session.scalar(
            select(GlobalMarketCoverage).where(
                GlobalMarketCoverage.fm_save_id == save_id,
                GlobalMarketCoverage.scope_key == scope_key,
            )
        )
        if row is None:
            row = GlobalMarketCoverage(
                fm_save_id=save_id,
                scope_key=scope_key,
                season_id=window.season_id,
                transfer_window_id=window.id,
            )
            session.add(row)
        scope_condition = _window_condition(window)
        if scope_condition is not None:
            scope_condition = scope_condition & (Transfer.to_club_id == club_id)
        else:
            scope_condition = Transfer.to_club_id == club_id
        scope = market_coverage.breakdown(session, save_id, scope_condition)
        row.country_id = str(nation) if nation else None
        row.league_id = str(league) if league else None
        row.club_id = int(club_id) if club_id else None
        row.discovered_count = scope.discovered
        row.captured_count = scope.captured
        # 只有真正验证通过的记录才计入 verified_count。
        row.verified_count = scope.verified
        row.failed_count = scope.failed + scope.unsupported
        row.source = "transfer_history"
        row.last_scanned_at = now
        row.coverage_status = COVERAGE_PARTIAL if scope.captured or scope.failed else COVERAGE_NOT_SCANNED
        row.detail_json = (
            f'{{"review_required": {scope.review_required}, "imported": {scope.imported}, '
            f'"auto_captured": {scope.auto_captured}, "unclassified": {scope.unclassified}, '
            f'"scope_rows": {int(group_count)}}}'
        )
        touched += 1

    window.coverage_status = COVERAGE_PARTIAL if counts["captured"] else "UNKNOWN"
    window.last_scanned_at = now
    session.flush()
    return {
        "window_id": window.id,
        "scopes": touched,
        "discovered": counts["discovered"],
        "captured": counts["captured"],
        "verified": counts["verified"],
        "failed": counts["failed"],
        "unsupported": counts["unsupported"],
        "review_required": counts["review_required"],
        "imported": counts["imported"],
        "auto_captured": counts["auto_captured"],
    }


def coverage_summary(session: Session, save_id: int) -> dict[str, object]:
    windows = session.scalars(
        select(TransferWindow)
        .where(TransferWindow.fm_save_id == save_id)
        .order_by(TransferWindow.season_id.desc(), TransferWindow.window_type)
    ).all()
    rows = session.scalars(
        select(GlobalMarketCoverage).where(GlobalMarketCoverage.fm_save_id == save_id)
    ).all()
    by_status: dict[str, int] = {}
    for row in rows:
        by_status[row.coverage_status] = by_status.get(row.coverage_status, 0) + 1
    stats = market_coverage.breakdown(session, save_id)
    total_clubs = int(session.scalar(select(func.count()).select_from(Club).where(Club.fm_save_id == save_id)) or 0)
    discovered_scopes = len({row.club_id for row in rows if row.club_id is not None})
    return {
        "save_id": save_id,
        "windows": [
            {
                "id": window.id,
                "season_id": window.season_id,
                "window_type": window.window_type,
                "start_date": window.start_date.isoformat() if window.start_date else None,
                "end_date": window.end_date.isoformat() if window.end_date else None,
                "source": window.source,
                "coverage_status": window.coverage_status,
                "scan_status": window.scan_status,
                "window_status": (
                    classify_window(window.start_date, window.end_date, window.anchor_game_date)
                    if window.start_date
                    else WINDOW_DATE_UNKNOWN
                ),
                "last_scanned_at": window.last_scanned_at.isoformat() if window.last_scanned_at else None,
                "discovered": window_transfer_counts(session, save_id, window)["discovered"],
            }
            for window in windows
        ],
        "scopes": len(rows),
        "status_counts": by_status,
        "evidence": stats.payload(),
        "global_denominator": {
            "clubs_total": total_clubs,
            "clubs_discovered": discovered_scopes,
            "complete": bool(total_clubs and discovered_scopes >= total_clubs and stats.auto_verified > 0),
            "note": "全球覆盖必须有明确分母；只读到的俱乐部不能反推全球完整。",
        },
        "global_status": (
            COVERAGE_PARTIAL
            if any(row.coverage_status == COVERAGE_PARTIAL for row in rows)
            else "UNKNOWN"
        ),
        "global_complete": False,
        "note": "覆盖只统计已导入/已读取的真实交易；未确认范围不视为已完整扫描。",
    }
