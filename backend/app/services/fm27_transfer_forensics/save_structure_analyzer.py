"""分区结构分析：头、行数、行类型/状态分布（只读）。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .constants import TRANSFER_SECTION, kind_label, status_semantics
from .save_section_scanner import scan_sections, section_schema
from .transfer_record_discovery import RowWalk, walk_transfer_rows


@dataclass(frozen=True, slots=True)
class SectionStructure:
    section_bytes: int
    schema: int | None
    declared_rows: int
    parsed_rows: int
    empty_slots: int
    kind_counts: dict[int, int]
    status_by_kind: dict[int, dict[int, int]]
    error: str | None

    def to_dict(self) -> dict[str, object]:
        return {
            "section_bytes": self.section_bytes,
            "schema": self.schema,
            "declared_rows": self.declared_rows,
            "parsed_rows": self.parsed_rows,
            "empty_slots": self.empty_slots,
            "kind_counts": {kind_label(k): v for k, v in self.kind_counts.items()},
            "status_by_kind": {
                kind_label(kind): dict(counts) for kind, counts in self.status_by_kind.items()
            },
            "error": self.error,
        }


def analyze_walk(walk: RowWalk) -> SectionStructure:
    kinds = walk.kind_counts()
    return SectionStructure(
        section_bytes=walk.bytes_total,
        schema=walk.schema,
        declared_rows=walk.declared_rows,
        parsed_rows=walk.parsed_rows,
        empty_slots=walk.empty_slots,
        kind_counts=kinds,
        status_by_kind={kind: walk.status_counts(kind) for kind in kinds},
        error=walk.error,
    )


def analyze_section(data: bytes) -> SectionStructure:
    return analyze_walk(walk_transfer_rows(data))


def analyze_save(save_path: str | Path) -> dict[str, object]:
    """对真实存档做一次结构分析（只读）。"""

    from .save_section_scanner import read_section

    entries = scan_sections(save_path, names=[TRANSFER_SECTION])
    data = read_section(save_path, TRANSFER_SECTION)
    walk = walk_transfer_rows(data)
    structure = analyze_walk(walk)
    return {
        "save_path": str(save_path),
        "section": TRANSFER_SECTION,
        "scanner": [entry.to_dict() for entry in entries],
        "structure": structure.to_dict(),
        "semantics": {
            str(code): {
                "status": status_semantics(code).status,
                "verification": status_semantics(code).verification,
                "evidence": status_semantics(code).evidence,
            }
            for code in sorted(walk.status_counts())
        },
        "header_schema": section_schema(data),
    }
