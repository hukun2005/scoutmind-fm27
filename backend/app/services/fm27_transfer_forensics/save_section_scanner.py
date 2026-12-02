"""存档分区扫描（只读）。

只读取存档容器索引与指定分区，不写文件、不解压到磁盘。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from struct import Struct

from .constants import SECTION_TAG

_U16 = Struct("<H")


@dataclass(frozen=True, slots=True)
class SectionEntry:
    name: str
    decompressed_size: int
    sha256: str
    schema: int | None
    tag_hex: str

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "decompressed_size": self.decompressed_size,
            "sha256": self.sha256,
            "schema": self.schema,
            "tag_hex": self.tag_hex,
        }


def _container_module():
    import fmsave._container as container

    return container


def read_index(save_path: str | Path):
    """返回 fmsave 容器索引（只读）。"""

    return _container_module().read_index(Path(save_path))


def read_section(save_path: str | Path, name: str) -> bytes:
    """读取并解压一个分区。"""

    container = _container_module()
    index = container.read_index(Path(save_path))
    return container.read_section(index, name)


def read_section_from_index(index, name: str) -> bytes:
    return _container_module().read_section(index, name)


def section_names(save_path: str | Path) -> list[str]:
    index = read_index(save_path)
    return [entry.name for entry in index.entries]


def section_schema(data: bytes) -> int | None:
    """分区头里的 u16 schema；tag 不匹配时返回 None。"""

    if len(data) < len(SECTION_TAG) + 2 or not data.startswith(SECTION_TAG):
        return None
    return _U16.unpack_from(data, len(SECTION_TAG))[0]


def scan_sections(save_path: str | Path, *, names: list[str] | None = None) -> list[SectionEntry]:
    """扫描指定分区（默认只扫 transfer_man），统计大小/schema/哈希。"""

    index = read_index(save_path)
    wanted = names or ["transfer_man"]
    entries: list[SectionEntry] = []
    for name in wanted:
        try:
            data = read_section_from_index(index, name)
        except Exception:  # noqa: BLE001 - 缺失分区不应中断整体扫描
            continue
        entries.append(
            SectionEntry(
                name=name,
                decompressed_size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                schema=section_schema(data),
                tag_hex=data[:4].hex(),
            )
        )
    return entries
