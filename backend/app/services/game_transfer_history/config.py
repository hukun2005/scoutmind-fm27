"""FM27 直采引擎的常量与页面锚点。

锚点用于“页面状态机”：只有 OCR 同时命中页标题与列头才认为进入转会页面，
避免把新闻流/积分榜误当成转会表格。
"""

from __future__ import annotations

from pathlib import Path

#: 游戏进程名（不带扩展名，统一小写比较）。
GAME_PROCESS_NAMES = ("fm", "fm27", "footballmanager", "footballmanager27")
#: 窗口标题包含以下任一字符串即认为是 FM27。
GAME_WINDOW_TITLES = ("football manager 27", "football manager")
#: 游戏可执行文件候选（用于版本探测）。
GAME_EXECUTABLE_HINTS = ("fm.exe", "footballmanager.exe")

#: 转会历史页面标题锚点。
TRANSFER_PAGE_TITLE_ANCHORS = ("转会历史", "transfer history", "transfers")
#: 转会表格列头锚点（中文界面）。
COLUMN_HEADER_ANCHORS = {
    "date": ("日期", "date"),
    "player": ("球员", "player", "name"),
    "club": ("转自", "转至", "from", "to", "club"),
    "fee": ("费用", "fee", "cost", "转会费"),
}
#: 转入 / 转出 分节锚点。
SECTION_IN_ANCHORS = ("转入", "in", "incoming")
SECTION_OUT_ANCHORS = ("转出", "out", "outgoing")

#: 赛季选择器正则（2027/28赛季、2027/28 season）。
SEASON_PATTERN = r"(20\d{2})\s*[/／]\s*(\d{2})"
#: 窗口关键词。
SUMMER_ANCHORS = ("夏季", "夏窗", "summer", "july", "august")
WINTER_ANCHORS = ("冬季", "冬窗", "winter", "january", "february")

#: “未知/未披露金额”文本。
UNDISCLOSED_TOKENS = ("未披露", "保密", "未公开", "未公布", "undisclosed", "unknown", "-", "—")
#: “自由转会”文本。
FREE_TOKENS = ("自由转会", "免费", "免费转会", "博斯曼", "free", "bosman")
#: “租借”文本。
LOAN_TOKENS = ("租借", "loan", "借用")

#: 默认截图目录（相对仓库根；运行时可用环境变量覆盖）。
DEFAULT_ARTIFACT_ROOT = Path("artifacts") / "game-transfer"
#: 单个会话最多连续空白页（用于判定列表末尾）。
MAX_EMPTY_PAGES = 3
#: 单页最多等待游戏重绘时间（秒）。
PAGE_SETTLE_SECONDS = 1.2


def artifact_root(base: Path | None = None) -> Path:
    """返回证据根目录，并确保存在。"""

    root = Path(base) if base is not None else DEFAULT_ARTIFACT_ROOT
    root.mkdir(parents=True, exist_ok=True)
    return root
