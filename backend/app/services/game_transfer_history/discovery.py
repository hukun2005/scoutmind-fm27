"""FM27 游戏页面能力探测报告。

只记录**实测**结果：每项能力必须带 ``status`` 与 ``evidence``。没有实测到的项一律
``UNVERIFIED``，不得因为“应该有”而写成 ``VERIFIED``。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

VERIFIED = "VERIFIED"
PARTIAL = "PARTIAL"
UNSUPPORTED = "UNSUPPORTED"
UNVERIFIED = "UNVERIFIED"


@dataclass
class Capability:
    key: str
    label: str
    status: str
    evidence: str
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "status": self.status,
            "evidence": self.evidence,
            "notes": self.notes,
        }


@dataclass
class DiscoveryReport:
    game_version: str | None
    window_title: str | None
    captured_at: datetime
    capabilities: list[Capability] = field(default_factory=list)
    navigation: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def status_of(self, key: str) -> str:
        for capability in self.capabilities:
            if capability.key == key:
                return capability.status
        return UNVERIFIED

    def to_dict(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for capability in self.capabilities:
            counts[capability.status] = counts.get(capability.status, 0) + 1
        return {
            "game_version": self.game_version,
            "window_title": self.window_title,
            "captured_at": self.captured_at.isoformat(),
            "capabilities": [item.to_dict() for item in self.capabilities],
            "status_counts": counts,
            "navigation": self.navigation,
            "notes": list(self.notes),
        }


#: 2026-12-02 在真实 FM27（UnityWndClass，中文界面）实测得到的结论。
#: 证据截图保存在 ``artifacts/game-transfer/discovery/``（运行时由采集器复制）。
LIVE_OBSERVATIONS: list[Capability] = [
    Capability(
        "uia_text",
        "UI Automation 可读文本",
        UNSUPPORTED,
        "UIA 树只有 1 个 Pane，无任何子控件/文本",
        "FM27 为 Unity 自绘界面，必须走截图 + OCR",
    ),
    Capability(
        "global_transfer_list",
        "全球交易列表",
        UNSUPPORTED,
        "世界菜单（地球图标）只有 国家/地区、俱乐部、赛事、洲 四项，没有全球转会列表",
        "需按俱乐部/联赛逐项枚举",
    ),
    Capability(
        "club_transfer_history",
        "俱乐部转会历史页",
        VERIFIED,
        "招募 → 转会⌄ → 转会历史；打开埃弗顿 2027/28 赛季页面",
        "页面含 转入/转出 两个分节与赛季选择器",
    ),
    Capability(
        "season_selector",
        "历史赛季选择器",
        VERIFIED,
        "页面顶部显示 2027/28赛季，左右箭头可切换赛季",
        "可枚举过去赛季",
    ),
    Capability(
        "transfer_rows",
        "转会行（球员/双方/日期/费用）",
        VERIFIED,
        "埃弗顿页面读到 转入5条、转出5条，含日期、球员、俱乐部、€/£ 金额",
        "列头：日期/球员/转自|转至/出场/进球/助攻/最佳/红黄牌/评分/费用",
    ),
    Capability(
        "transfer_type",
        "交易类型（永久/租借/自由）",
        PARTIAL,
        "样本中出现 租借 标记；未出现自由转会样本",
        "自由转会需更多窗口样本验证",
    ),
    Capability(
        "pagination",
        "分页 / 滚动加载",
        UNVERIFIED,
        "单页 5 条样本未触发分页",
        "需在交易量大的俱乐部验证‘下一页/滚动’",
    ),
    Capability(
        "summer_window",
        "已结束夏窗",
        UNVERIFIED,
        "尚未按窗口维度扫描",
        "赛季页混合展示，窗口需从日期推断",
    ),
    Capability(
        "winter_window",
        "已结束冬窗",
        UNVERIFIED,
        "尚未按窗口维度扫描",
        "同上",
    ),
    Capability(
        "global_coverage",
        "全球覆盖率",
        UNSUPPORTED,
        "无全球页面，覆盖率只能按俱乐部/联赛枚举后的分母计算",
        "分母必须来自实际发现的俱乐部数量",
    ),
]


def default_discovery_report(
    *,
    game_version: str | None = None,
    window_title: str | None = None,
) -> DiscoveryReport:
    return DiscoveryReport(
        game_version=game_version,
        window_title=window_title,
        captured_at=datetime.now(timezone.utc),
        capabilities=[Capability(**item.__dict__) for item in LIVE_OBSERVATIONS],
        navigation={
            "open_transfer_history": [
                "点击顶部导航 招募",
                "点击子导航 转会⌄",
                "点击 转会历史",
                "在赛季选择器选择目标赛季",
            ],
            "world_menu": {
                "entry": "顶部右侧地球图标",
                "items": ["国家/地区", "俱乐部", "赛事", "洲"],
            },
            "safety": "所有操作仅限打开菜单/切换页面/翻页；禁止报价、签约、出售、保存存档",
        },
        notes=[
            "FM27 中文界面由 OCR 识别，OCR 会在 CJK 字符间插入空格，解析前必须压缩。",
            "OCR 常把 € 识别为 C/£，金额解析保留原始文本并标记歧义。",
        ],
    )


__all__ = [
    "Capability",
    "DiscoveryReport",
    "LIVE_OBSERVATIONS",
    "PARTIAL",
    "UNSUPPORTED",
    "UNVERIFIED",
    "VERIFIED",
    "default_discovery_report",
]
