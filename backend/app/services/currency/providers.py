"""汇率来源：离线打包快照 + 在线最新汇率。

在线源 ``open.er-api.com`` 是免费、无需 Key 的公开接口；它只提供"最新"汇率，
因此历史换算依赖应用运行期间累积的按日快照（:class:`CurrencyRateSnapshot`）。
没有可靠历史快照时不换算，绝不用今天的汇率回填历史交易。

网络失败只抛出可读错误，不修改数据库；调用方决定是否保留旧缓存。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from typing import Any, Callable

from sqlalchemy.orm import Session

from .constants import BASE_CURRENCY, RATE_SOURCE_BUNDLED, RATE_SOURCE_ONLINE, SUPPORTED_CURRENCIES
from .engine import latest_snapshot, upsert_snapshot

ONLINE_URL = "https://open.er-api.com/v6/latest/EUR"
REQUEST_TIMEOUT_SECONDS = 10

#: 真实打包快照（2026-11-29 从 open.er-api.com 获取）。只作为离线兜底，
#: 明确标注来源与日期，不代表 FM27 游戏内成交价。
BUNDLED_SNAPSHOT: dict[str, Any] = {
    "base_currency": "EUR",
    "effective_date": "2026-11-29",
    "source": RATE_SOURCE_BUNDLED,
    "rates": {
        "EUR": "1",
        "GBP": "0.835361",
        "USD": "1.094528",
        "CNY": "7.302547",
        "JPY": "174.587691",
    },
}


class RateProviderError(RuntimeError):
    """在线汇率获取失败（网络/HTTP/数据格式）。"""


def _default_fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "ScoutMind/4.5.4"})
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return response.read()


def fetch_latest_rates(fetch: Callable[[str], bytes] | None = None) -> dict[str, Any]:
    """获取最新汇率并规范化为快照参数；不写数据库。"""
    opener = fetch or _default_fetch
    try:
        raw = opener(ONLINE_URL)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RateProviderError(f"无法连接汇率服务：{exc}") from exc
    try:
        payload = json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RateProviderError("汇率服务返回的内容不是有效 JSON") from exc
    if not isinstance(payload, dict) or payload.get("result") != "success":
        raise RateProviderError("汇率服务返回失败或无结果")
    rates = payload.get("rates")
    if not isinstance(rates, dict):
        raise RateProviderError("汇率服务返回的数据缺少 rates")
    selected = {
        code: str(rates[code])
        for code in SUPPORTED_CURRENCIES
        if code in rates and isinstance(rates[code], (int, float))
    }
    if BASE_CURRENCY not in selected:
        selected[BASE_CURRENCY] = "1"
    if len(selected) <= 1:
        raise RateProviderError("汇率服务没有返回任何受支持币种")
    effective = _parse_effective_date(payload.get("time_last_update_utc"))
    return {
        "base_currency": BASE_CURRENCY,
        "effective_date": effective,
        "rates": selected,
        "source": RATE_SOURCE_ONLINE,
    }


def _parse_effective_date(value: Any) -> date:
    if isinstance(value, str):
        text = value.strip()
        for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%d"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
    return datetime.now(timezone.utc).date()


def refresh_online_rates(db: Session, fetch: Callable[[str], bytes] | None = None) -> dict[str, Any]:
    """拉取在线汇率并写入快照；返回快照摘要。失败抛 :class:`RateProviderError`。"""
    data = fetch_latest_rates(fetch)
    snapshot = upsert_snapshot(
        db,
        rates=data["rates"],
        source=data["source"],
        effective_date=data["effective_date"],
        notes="在线刷新",
    )
    return {
        "snapshot_id": snapshot.id,
        "base_currency": snapshot.base_currency,
        "effective_date": snapshot.effective_date.isoformat(),
        "source": snapshot.source,
        "rates": json.loads(snapshot.rates_json),
        "fetched_at": snapshot.fetched_at.isoformat() + "Z",
    }


def ensure_bundled_snapshot(db: Session) -> None:
    """没有可用汇率时写入真实打包快照（幂等），保证离线可用且来源可追溯。"""
    if latest_snapshot(db) is not None:
        return
    upsert_snapshot(
        db,
        rates=BUNDLED_SNAPSHOT["rates"],
        source=RATE_SOURCE_BUNDLED,
        effective_date=date.fromisoformat(BUNDLED_SNAPSHOT["effective_date"]),
        notes="应用内置真实快照，仅用于离线显示；不代表游戏内成交价",
    )
    db.commit()


def save_manual_rates(db: Session, rates: dict[str, Any], *, effective_date: date | None = None) -> dict[str, Any]:
    """保存用户手动汇率（来源标记为 manual，可审计、可被在线刷新覆盖）。"""
    from .constants import RATE_SOURCE_MANUAL

    snapshot = upsert_snapshot(
        db,
        rates=rates,
        source=RATE_SOURCE_MANUAL,
        effective_date=effective_date or date.today(),
        is_manual=True,
        notes="用户手动设置",
    )
    db.commit()
    return {
        "snapshot_id": snapshot.id,
        "base_currency": snapshot.base_currency,
        "effective_date": snapshot.effective_date.isoformat(),
        "source": snapshot.source,
        "rates": json.loads(snapshot.rates_json),
    }
