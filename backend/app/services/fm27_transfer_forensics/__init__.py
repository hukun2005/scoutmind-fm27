"""V4.5.3-R1 FM27 转会数据取证包。

目标：证明 FM27 原始存档里到底有哪些转会数据，而不是假设。

模块划分：

* :mod:`save_section_scanner` —— 枚举存档分区与 schema；
* :mod:`save_structure_analyzer` —— 解析分区头、行数、行类型/状态分布；
* :mod:`schema_registry` —— build/schema 版本闸门与字段语义验证登记；
* :mod:`transfer_record_discovery` —— 逐行遍历 ``transfer_man`` 原始记录；
* :mod:`transfer_clause_discovery` —— 从真实行中提取分期/出场/国家队/二转条款；
* :mod:`field_semantics_validator` —— 用真实数据统计验证状态码与类型码语义；
* :mod:`object_reference_graph` —— 球员/俱乐部/交易原始引用关系；
* :mod:`runtime_memory_inspector` —— 运行时内存能力探测（当前无已验证偏移，明确 BLOCKED）；
* :mod:`forensics_report` —— 汇总取证报告。

只读：不写存档、不读进程内存、不操作游戏界面。
"""

from __future__ import annotations

from .constants import (
    LEDGER_ELIGIBLE_KINDS,
    SUPPORTED_SECTION_SCHEMAS,
    TRANSFER_SECTION,
)
from .schema_registry import SchemaGateError, TransferSchemaProfile, resolve_profile
from .transfer_record_discovery import RawTerms, RawTransferRow, iter_transfer_rows

__all__ = [
    "LEDGER_ELIGIBLE_KINDS",
    "SUPPORTED_SECTION_SCHEMAS",
    "TRANSFER_SECTION",
    "RawTerms",
    "RawTransferRow",
    "SchemaGateError",
    "TransferSchemaProfile",
    "iter_transfer_rows",
    "resolve_profile",
]
