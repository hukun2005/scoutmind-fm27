"""V4.5.3-R1 存档底层取证探针（只读）。

目标：在真实 FM27 存档的**容器目录**中寻找与转会 / 条款 / 交易历史相关的 section，
并给出可复核的原始证据（section 名称、压缩/解压大小、头部字节、命中字符串）。

不做任何写入；只读快照或只读打开源文件。
用法：
    backend\\.venv\\Scripts\\python.exe scripts\\v453r1_save_forensics.py --save <path>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fmsave import _container  # noqa: E402

OUT = REPO_ROOT / "artifacts" / "v4.5.3-r1" / "save_forensics.json"

KEYWORDS = (
    "transfer",
    "deal",
    "clause",
    "negotiat",
    "offer",
    "loan",
    "history",
    "hist",
    "move",
    "fee",
    "bonus",
    "sell_on",
    "sellon",
    "buyout",
    "option",
)

STRING_PATTERNS = (
    re.compile(rb"(?i)transfer[_a-z]{0,40}"),
    re.compile(rb"(?i)deal[_a-z]{0,40}"),
    re.compile(rb"(?i)clause[_a-z]{0,40}"),
    re.compile(rb"(?i)sell[ _-]?on[_a-z]{0,30}"),
    re.compile(rb"(?i)buy[ _-]?out[_a-z]{0,30}"),
)


def _log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def _strings(data: bytes, limit: int = 20) -> list[str]:
    found: list[str] = []
    for pattern in STRING_PATTERNS:
        for match in pattern.finditer(data):
            text = match.group(0)
            try:
                decoded = text.decode("ascii", errors="ignore")
            except Exception:  # noqa: BLE001
                continue
            if decoded and decoded not in found:
                found.append(decoded)
                if len(found) >= limit:
                    return found
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="FM27 save container forensics")
    parser.add_argument("--save", required=True)
    parser.add_argument("--max-section-mb", type=float, default=64.0)
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args()

    path = Path(args.save)
    _log(f"读取容器目录：{path.name}")
    index = _container.read_index(path)
    entries = list(index.entries)
    _log(f"目录条目 {len(entries)} 个，section {len(index.sections)} 个")

    named = [
        {
            "name": entry.name,
            "extension": entry.extension,
            "compressed": entry.compressed_size,
            "decompressed": entry.decompressed_size,
            "section": entry.is_section,
        }
        for entry in entries
    ]
    candidates = [
        item
        for item in named
        if any(keyword in item["name"].lower() for keyword in KEYWORDS)
    ]
    _log(f"关键词命中 section/条目：{len(candidates)}")
    for item in candidates:
        _log(f"  {item['name']}.{item['extension']}  {item['decompressed']} bytes")

    details: list[dict[str, object]] = []
    cap = int(args.max_section_mb * 1024 * 1024)
    for item in candidates:
        record: dict[str, object] = {"name": item["name"], **item}
        name = str(item["name"])
        if item["decompressed"] and item["decompressed"] > cap:
            record["skipped_reason"] = "decompressed_size_over_cap"
            details.append(record)
            continue
        try:
            data = _container.read_section(index, name)
        except Exception as exc:  # noqa: BLE001
            record["error"] = f"{type(exc).__name__}: {exc}"
            details.append(record)
            continue
        record["read_bytes"] = len(data)
        record["sha256"] = hashlib.sha256(data).hexdigest()
        record["head_hex"] = data[:64].hex()
        record["strings"] = _strings(data)
        record["nonzero_bytes"] = sum(1 for byte in data[:1_000_000] if byte)
        details.append(record)

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "save_file_name": path.name,
        "container_entries": len(entries),
        "sections": len(index.sections),
        "all_entry_names": [item["name"] for item in named],
        "keyword_candidates": candidates,
        "candidate_details": details,
        "honesty": {
            "read_only": True,
            "note": (
                "section 名称命中只说明存在相关数据块，不等于已解析出交易账本；"
                "字段级语义必须继续用真实样本验证。"
            ),
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    _log(f"证据：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
