"""FM27 游戏内转会历史采集 CLI（V4.5.2）。

由桌面 Agent 或用户手动运行。三种模式：

1. ``--discover``：输出页面能力探测报告（无需截图）；
2. ``--image 截图.png``：离线回放一张真实截图，完成 OCR/解析/落库；
3. ``--live``：对当前 FM27 窗口执行一次只读采集（游戏必须在前台）。

示例::

    python scripts/game_transfer_collector_cli.py --image artifacts/fm_transfer_history.png \
        --page-club 埃弗顿足球俱乐部 --season 2027/28 --save-id 1 --session-key everton-2027

安全：本工具只读取屏幕；``--live-nav`` 仅用于已校准的只读导航配方。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND = REPO_ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.game_transfer_history.capture import focus_game_window  # noqa: E402
from app.services.game_transfer_history.checkpoint import CheckpointStore  # noqa: E402
from app.services.game_transfer_history.collector import (  # noqa: E402
    CollectorConfig,
    GameTransferHistoryCollector,
    PageCaptureError,
    UserActivityPause,
    capture_page_from_image,
    setup_runtime,
)
from app.services.game_transfer_history.config import artifact_root  # noqa: E402
from app.services.game_transfer_history.discovery import default_discovery_report  # noqa: E402
from app.services.game_transfer_history.ocr import WindowsOcrEngine  # noqa: E402


def _open_db(save_id: int):
    from app.db import SessionLocal
    from app.models import FmSave

    db = SessionLocal()
    save = db.get(FmSave, save_id)
    if save is None:
        raise SystemExit(f"存档 {save_id} 不存在")
    return db, save


def _engine():
    if not WindowsOcrEngine.is_available():
        raise SystemExit("当前环境没有 Windows OCR（winrt）可用")
    return WindowsOcrEngine()


def main() -> int:
    parser = argparse.ArgumentParser(description="FM27 游戏内转会历史采集")
    parser.add_argument("--image", help="离线回放的真实截图路径")
    parser.add_argument("--live", action="store_true", help="采集当前 FM27 窗口")
    parser.add_argument("--live-nav", action="store_true", help="按只读配方导航到转会历史后采集")
    parser.add_argument("--discover", action="store_true", help="输出页面能力探测报告")
    parser.add_argument("--save-id", type=int, help="写入数据库的存档 id（缺省只输出 JSON）")
    parser.add_argument("--session-key", default="manual")
    parser.add_argument("--scope", default="club")
    parser.add_argument("--page-club", dest="scope_ref", default=None)
    parser.add_argument("--season", default=None)
    parser.add_argument("--window", default=None)
    parser.add_argument("--artifact-dir", default=None)
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    setup_runtime()

    if args.discover:
        report = default_discovery_report()
        payload = report.to_dict()
        _emit(payload, args.json_out)
        return 0

    if not args.image and not args.live and not args.live_nav:
        parser.error("需要 --image / --live / --live-nav / --discover 之一")

    db = save = None
    if args.save_id:
        db, save = _open_db(args.save_id)

    config = CollectorConfig(
        save_id=args.save_id,
        session_key=args.session_key,
        scope=args.scope,
        scope_ref=args.scope_ref,
        season=args.season,
        window=args.window,
        artifact_dir=Path(args.artifact_dir) if args.artifact_dir else None,
    )
    checkpoint_path = artifact_root(config.artifact_dir) / f"checkpoint-{args.save_id or 'offline'}.json"
    checkpoint = CheckpointStore.load(checkpoint_path)
    ocr = _engine()

    try:
        if args.image:
            from PIL import Image

            image = Image.open(args.image)
            captured = capture_page_from_image(
                image,
                config=config,
                ocr=ocr,
                checkpoint=checkpoint,
                page_index=0,
                db=db,
                save=save,
            )
        else:
            collector = GameTransferHistoryCollector(config, ocr=ocr, checkpoint=checkpoint, db=db, save=save)
            if args.live_nav:
                from app.services.game_transfer_history.navigation import Fm27Navigator

                if not focus_game_window():
                    raise SystemExit("无法把 FM27 切换到前台，导航中止")
                navigator = Fm27Navigator()
                if not navigator.open_transfer_history_guided(ocr=ocr):
                    raise SystemExit("导航失败：未能识别到转会历史页面")
            captured = collector.capture_current_page(page_index=0)
    except UserActivityPause as exc:
        print(json.dumps({"status": "paused", "reason": str(exc)}, ensure_ascii=False))
        return 2
    except PageCaptureError as exc:
        print(json.dumps({"status": "failed", "reason": str(exc)}, ensure_ascii=False))
        return 3

    if db is not None:
        db.commit()

    payload = {
        "status": "ok",
        "page": captured.to_dict(),
        "checkpoint": checkpoint.summary(),
    }
    _emit(payload, args.json_out)
    return 0


def _emit(payload: dict, json_out: str | None) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    if json_out:
        path = Path(json_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    raise SystemExit(main())
