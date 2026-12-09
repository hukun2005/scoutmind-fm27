"""FM27 存档标签流读取器（只读）。

`game_db` 是自描述的标签流：``4 字节标签（倒序）+ 0x01 + 类型字节 + 值``。
本工具解包主帧并遍历标签流，供逆向时打印记录片段、检索字段。

用法：
    python tools/fm_save_tags.py <save.fm> --start 20874906 --count 40
    python tools/fm_save_tags.py <save.fm> --scan-tag cash
"""

from __future__ import annotations

import argparse
import struct
from datetime import date
from pathlib import Path

import zstandard as zstd

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
TYPE_NIL = 0x00
TYPE_U32 = {0x01, 0x02, 0x03, 0x0B, 0x0F}
TYPE_LIST = 0x0A
TYPE_U8 = 0x11
TYPE_U16 = 0x12
TYPE_STRING = 0x1A
MAX_STRING = 4096


def main_frame(save: Path) -> bytes:
    """返回主数据库帧解压后的字节。"""
    data = save.read_bytes()
    offsets = [i for i in range(len(data)) if data.startswith(ZSTD_MAGIC, i)]
    for off in offsets:
        try:
            blob = zstd.ZstdDecompressor().decompressobj().decompress(data[off:])
        except zstd.ZstdError:
            continue
        if len(blob) > 1_000_000 and blob[2:6] == b"tad.":
            return blob
    raise SystemExit("no database frame found")


def decode_date(raw: int) -> date | None:
    """FM 的日期是 ``(year << 9) | (month << 5) | day`` 风格；无法解码时返回 None。"""
    year = raw >> 9
    month = (raw >> 5) & 0x0F
    day = raw & 0x1F
    if not (1900 <= year <= 2200 and 1 <= month <= 12 and 1 <= day <= 31):
        return None
    return date(year, month, day)


def walk(blob: bytes, start: int, limit: int | None = None):
    """从 start 顺序读取标签记录；遇到无法读取的字节即停止。"""
    end = min(limit or len(blob), len(blob))
    pos = start
    while pos + 6 <= end:
        tag = blob[pos:pos + 4]
        if any(byte < 0x20 or byte > 0x7E for byte in tag):
            return
        if blob[pos + 4] != 0x01:
            return
        kind = blob[pos + 5]
        value_pos = pos + 6
        if kind == TYPE_NIL:
            value, next_pos = None, value_pos
        elif kind == TYPE_U8:
            value, next_pos = blob[value_pos], value_pos + 1
        elif kind == TYPE_U16:
            value, next_pos = struct.unpack_from("<H", blob, value_pos)[0], value_pos + 2
        elif kind in TYPE_U32 or kind == TYPE_LIST:
            value, next_pos = struct.unpack_from("<I", blob, value_pos)[0], value_pos + 4
        elif kind == TYPE_STRING:
            size = struct.unpack_from("<I", blob, value_pos)[0]
            if size > MAX_STRING or value_pos + 4 + size > end:
                return
            raw = blob[value_pos + 4:value_pos + 4 + size]
            value, next_pos = raw.decode("utf-8", "replace"), value_pos + 4 + size
        else:
            return
        yield tag[::-1].decode("ascii").strip(), kind, value, pos
        pos = next_pos


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("save", type=Path)
    parser.add_argument("--start", type=int, default=None)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--scan-tag", default=None)
    args = parser.parse_args()

    blob = main_frame(args.save)
    print(f"main frame {len(blob)} bytes")

    if args.scan_tag:
        pattern = args.scan_tag.encode("ascii")[::-1] + b"\x01"
        hits = 0
        pos = blob.find(pattern)
        while pos >= 0 and hits < 10:
            print("== hit at", pos)
            for tag, kind, value, offset in walk(blob, pos):
                print(f"   {offset:9d} {tag:6s} kind={kind:02x} value={value!r}")
                if tag == args.scan_tag:
                    break
            hits += 1
            pos = blob.find(pattern, pos + 1)
        return 0

    if args.start is None:
        raise SystemExit("--start or --scan-tag required")
    for index, (tag, kind, value, offset) in enumerate(walk(blob, args.start)):
        print(f"{offset:9d} {tag:6s} kind={kind:02x} value={value!r}")
        if index + 1 >= args.count:
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
