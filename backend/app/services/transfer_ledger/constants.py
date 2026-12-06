"""账本常量：交易类型、验证等级、学习资格。"""

from __future__ import annotations

TRANSFER_PERMANENT = "PERMANENT"
TRANSFER_LOAN = "LOAN"
#: 仅有“明确证据”（例如合同到期/解约记录）时才允许使用 FREE。
TRANSFER_FREE = "FREE"
#: 无卖方且费用为 0，但缺少自由转会证据：只能标记为“未确认自由转会”。
TRANSFER_FREE_UNVERIFIED = "FREE_UNVERIFIED"

STATUS_COMPLETED = "completed"
STATUS_PENDING = "pending"

VERIFIED = "VERIFIED"
PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
UNVERIFIED = "UNVERIFIED"

#: 只有这两种状态允许进入事实库（PENDING 只作为候选，learning_eligible=False）。
STORABLE_STATUSES = frozenset({STATUS_COMPLETED, STATUS_PENDING})

#: AI 学习只接受完全验证的已完成交易。
LEARNING_ELIGIBLE_VERIFICATION = VERIFIED
LEARNING_ELIGIBLE_STATUS = STATUS_COMPLETED

SOURCE_NAME = "fm27_transfer_man"
#: 球员俱乐部关联来源：直接来自存档 players 表的 club_uid 字段。
CLUB_LINK_SOURCE = "player_club_field"
LEDGER_ALGORITHM_VERSION = "v4.5.3-r1.1"
