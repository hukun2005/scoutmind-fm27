"""V4.5.3-R1 `transfer_man` 原始行取证（只读）。

fmsave 的 transfer_offers reader 只保留“执教俱乐部 + 活跃状态”的报价；
本探针复用其**行边界解析**，但遍历主列表中的**全部行**，输出：

* 行类型（kind）分布；
* 状态码分布；
* 真实样本（球员选择子、买方/卖方 team id、费用、日期）。

只读快照，不写存档、不操作游戏。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from struct import Struct

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fmsave import _container  # noqa: E402
from fmsave._scan import decode_date, read_u16  # noqa: E402
from fmsave.readers.transfer_offers import (  # noqa: E402
    _BID_FIELDS,
    _ORDINAL_AT,
    _PERSON_SELECTOR_AT,
    _PRIMARY_COUNT_AT,
    _PRIMARY_START,
    _ROW_TAG,
    _SECTION_TAG,
    _SELLER_TEAM_AT,
    _STATUS_AT,
    _SUBMITTED_DATE_AT,
    _TRANSFER_DATE_AT,
    _row_end,
)

OUT = REPO_ROOT / "artifacts" / "v4.5.3-r1" / "transfer_man_probe.json"


def _log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Walk every transfer_man row")
    parser.add_argument("--save", required=True)
    parser.add_argument("--out", default=str(OUT))
    parser.add_argument("--limit", type=int, default=15)
    args = parser.parse_args()

    index = _container.read_index(Path(args.save))
    data = _container.read_section(index, "transfer_man")
    _log(f"transfer_man 解压后 {len(data)} 字节，schema={read_u16(data, len(_SECTION_TAG))}")
    if not data.startswith(_SECTION_TAG):
        raise SystemExit("section header 不匹配，拒绝解析")

    count = Struct("<I").unpack_from(data, _PRIMARY_COUNT_AT)[0]
    _log(f"主列表声明行数：{count}")
    cursor = _PRIMARY_START
    kind_counts: Counter[int] = Counter()
    status_by_kind: dict[int, Counter[int]] = {}
    samples: list[dict[str, object]] = []
    row_errors = 0
    for ordinal in range(count):
        if cursor >= len(data):
            _log("行数据提前结束")
            break
        if data[cursor] == 0:
            kind_counts[-1] += 1
            cursor += 1
            continue
        kind = data[cursor]
        try:
            end = _row_end(data, cursor, "probe")
        except Exception as exc:  # noqa: BLE001
            row_errors += 1
            if row_errors <= 3:
                _log(f"第 {ordinal} 行边界解析失败：{type(exc).__name__}: {exc} @ {cursor}")
            break
        kind_counts[kind] += 1
        if not data.startswith(_ROW_TAG, cursor + 1):
            cursor = end
            continue
        status = data[cursor + _STATUS_AT]
        status_by_kind.setdefault(kind, Counter())[status] += 1
        if len(samples) < args.limit:
            person, buyer, registration, fee = _BID_FIELDS.unpack_from(
                data, cursor + _PERSON_SELECTOR_AT
            )
            samples.append(
                {
                    "ordinal": ordinal,
                    "kind": kind,
                    "status": status,
                    "person_selector": person,
                    "buyer_team_id": buyer,
                    "registration_team_id": registration,
                    "fee_raw": fee,
                    "seller_team_id": Struct("<I").unpack_from(data, cursor + _SELLER_TEAM_AT)[0],
                    "submitted_on": str(decode_date(data, cursor + _SUBMITTED_DATE_AT)),
                    "transfer_date": str(decode_date(data, cursor + _TRANSFER_DATE_AT)),
                    "ordinal_matches": Struct("<I").unpack_from(data, cursor + _ORDINAL_AT)[0]
                    == ordinal,
                }
            )
        cursor = end

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "section": "transfer_man",
        "bytes": len(data),
        "schema": read_u16(data, len(_SECTION_TAG)),
        "declared_rows": count,
        "kind_counts": dict(kind_counts),
        "status_by_kind": {str(k): dict(v) for k, v in status_by_kind.items()},
        "samples": samples,
        "row_errors": row_errors,
        "honesty": {
            "read_only": True,
            "note": "仅证明行可遍历与字段可读；状态码语义仍需与游戏内真实交易对照验证。",
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    _log(f"kind 分布：{dict(kind_counts)}")
    _log(f"status 分布：{payload['status_by_kind']}")
    _log(f"样本：{len(samples)}，错误：{row_errors}")
    _log(f"证据：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
