"""FM27 存档只读探针：解包 tad 容器、解析类型目录、定位转会相关类型。

只读：不修改存档，不写数据库。用途是把 `hu kun-阿森纳.fm` 的结构事实固定下来，
为后续 `.fm` 解析器提供可复现的起点。

用法：
    python tools/fm_save_probe.py <save.fm> [--types PAST_TRANSFER,STARTING_LOAN]

已确认（2026-12-09，构建 26797085，存档 71,477,639 字节）：
- 文件头 ``02 01 "fmf."``，首个 zstd 帧在偏移 26，主数据库帧在偏移 8199，
  解压后约 184 MB；
- 帧 2742 是类型目录：``u32 len + ASCII name + u32 0`` 重复，共 473 项；
- 目录里存在 ``PAST_TRANSFER``、``STARTING_LOAN``、``STARTING_PAST_TRANSFER``，
  说明转会历史确实保存在存档里；
- 目录不含每类对象的数量或偏移，对象体在主帧中，按类型组织，尚未解码。
"""

from __future__ import annotations

import argparse
import re
import struct
from pathlib import Path

import zstandard as zstd

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
CATALOG_FRAME_OFFSET = 2742


def frame_offsets(data: bytes) -> list[int]:
    """所有 zstd 帧起始偏移。"""
    return [match.start() for match in re.finditer(re.escape(ZSTD_MAGIC), data)]


def decompress_frame(data: bytes, offset: int) -> bytes | None:
    """解压单个帧；失败返回 None（偏移可能落在非帧数据里）。"""
    try:
        return zstd.ZstdDecompressor().decompressobj().decompress(data[offset:])
    except zstd.ZstdError:
        return None


def parse_catalog(blob: bytes) -> list[str]:
    """解析类型目录：u32 长度 + ASCII 名称 + u32 保留位。"""
    names: list[str] = []
    index = 10
    while index < len(blob) - 8:
        size = struct.unpack_from("<I", blob, index)[0]
        if 1 <= size <= 120 and index + 8 + size <= len(blob):
            name = blob[index + 4:index + 4 + size]
            if all(32 <= byte < 127 for byte in name) and bytes([name[0]]).isalpha():
                names.append(name.decode("ascii"))
                index += 8 + size
                continue
        index += 1
    return names


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("save", type=Path)
    parser.add_argument(
        "--types",
        default="PAST_TRANSFER,STARTING_LOAN,STARTING_PAST_TRANSFER,PLAYER,CLUB,TEAM",
        help="逗号分隔的类型名，打印其目录序号",
    )
    args = parser.parse_args()

    data = args.save.read_bytes()
    frames = frame_offsets(data)
    print(f"file bytes      : {len(data)}")
    print(f"zstd frames     : {len(frames)} (first offsets {frames[:5]})")

    catalog = decompress_frame(data, CATALOG_FRAME_OFFSET)
    if catalog is None:
        print("catalog frame  : cannot decompress")
        return 1
    names = parse_catalog(catalog)
    print(f"catalog entries : {len(names)}")

    for raw in args.types.split(","):
        name = raw.strip()
        if not name:
            continue
        print(f"  {name:24s} index={names.index(name) if name in names else 'absent'}")

    main = decompress_frame(data, frames[3]) if len(frames) > 3 else None
    if main is not None:
        print(f"main frame      : {len(main)} bytes")
        for needle in (b"PAST_TRANSFER", b"STARTING_LOAN", b"STARTING_PAST_TRANSFER"):
            print(f"  {needle.decode():24s} occurrences={main.count(needle)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
