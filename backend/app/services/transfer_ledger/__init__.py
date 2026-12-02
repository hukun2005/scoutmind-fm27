"""V4.5.3-R1 统一转会账本与完整条款数据库。

数据来源：FM27 原始存档 ``transfer_man`` 分区（见 ``fm27_transfer_forensics``）。
原则：

* 只保存真实读取到的字段；未读取字段保持 NULL；
* 候选/未验证记录不得进入事实库与 AI 学习；
* 没有条款记录 ≠ 没有条款，必须区分 ``TERMS_*`` 状态；
* 被动同步只读存档，不操作游戏界面、不写内存。
"""

from __future__ import annotations

from .extractor import ExtractionResult, LedgerRecord, extract_from_save
from .repository import TransferLedgerRepository

__all__ = ["ExtractionResult", "LedgerRecord", "TransferLedgerRepository", "extract_from_save"]
