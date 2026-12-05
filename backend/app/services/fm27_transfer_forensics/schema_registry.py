"""版本闸门：只有登记过的 FM27 build + 分区 schema 才允许解析。

规则（任务书第十一条）：

* 每个 build 必须有独立结构注册表和字段语义验证记录；
* 新版本不允许直接复用未经验证的内存偏移；
* 不支持的游戏版本必须安全停止，而不是“猜着读”。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .constants import SUPPORTED_SECTION_SCHEMAS, TRANSFER_SECTION


class SchemaGateError(RuntimeError):
    """存档的 build/schema 不在已验证范围内，必须停止解析。"""


@dataclass(frozen=True, slots=True)
class TransferSchemaProfile:
    """一次真实取证确认过的结构定义。"""

    build: str
    section: str
    section_schema: int
    row_layout: str
    verification: str
    evidence: str
    verified_rows: int = 0
    verified_at: str = ""
    offsets: dict[str, int] = field(default_factory=dict)

    @property
    def is_verified(self) -> bool:
        return self.verification in {"VERIFIED", "VERIFIED_BY_LOCAL_EVIDENCE"}


#: 实测登记表。build 字符串来自 fmsave 的 ``SaveInfo.build``。
PROFILES: dict[tuple[str, int], TransferSchemaProfile] = {
    ("27.1.0+2505117", 36): TransferSchemaProfile(
        build="27.1.0+2505117",
        section=TRANSFER_SECTION,
        section_schema=36,
        row_layout="fmsave.transfer_offers.row_end/v1",
        verification="VERIFIED_BY_LOCAL_EVIDENCE",
        evidence=(
            "真实存档 hu kun-埃弗顿.fm：11,026,043 字节，21,608 行，0 行边界错误；"
            "fmsave 0.17.0 对 27.1.0+2505117 标记为 unverified build，"
            "但 transfer_man schema=36 的行遍历与字段读取在本机实测一致。"
        ),
        verified_rows=21608,
        verified_at="2026-12-02",
        offsets={
            "person_selector": 3,
            "buyer_team": 7,
            "registration_team": 11,
            "fee": 15,
            "ordinal": 21,
            "status": 29,
            "transfer_date": 60,
            "seller_team": 69,
            "submitted_date": 75,
        },
    ),
    ("27.1.1+2511875", 36): TransferSchemaProfile(
        build="27.1.1+2511875",
        section=TRANSFER_SECTION,
        section_schema=36,
        row_layout="fmsave.transfer_offers.row_end/v1",
        verification="VERIFIED_BY_LOCAL_EVIDENCE",
        evidence=(
            "真实存档 hu kun-埃弗顿.fm（27.1.1+2511875，schema=36）："
            "transfer_man 解压后 11,026,043 字节，声明 21,608 行，行边界错误 0；"
            "前 10 行 ordinal 全部与声明序号一致，球员/买方/卖方/费用/日期字段可读。"
            "与已登记的 27.1.0+2505117 / schema 36 使用同一 schema 与偏移。"
        ),
        verified_rows=21608,
        verified_at="2026-12-05",
        offsets={
            "person_selector": 3,
            "buyer_team": 7,
            "registration_team": 11,
            "fee": 15,
            "ordinal": 21,
            "status": 29,
            "transfer_date": 60,
            "seller_team": 69,
            "submitted_date": 75,
        },
    ),
}

#: 已知但尚未取得真实样本的 schema：只允许“只读发现”，不得写入事实库。
PENDING_SCHEMAS: frozenset[int] = frozenset({35})


def resolve_profile(build: str | None, section_schema: int | None) -> TransferSchemaProfile:
    """返回已验证 profile；不满足闸门时抛 :class:`SchemaGateError`。"""

    if section_schema is None:
        raise SchemaGateError("无法读取 transfer_man 分区 schema，拒绝解析")
    if section_schema not in SUPPORTED_SECTION_SCHEMAS:
        raise SchemaGateError(
            f"transfer_man schema={section_schema} 未在支持列表 "
            f"{sorted(SUPPORTED_SECTION_SCHEMAS)} 中，拒绝复用未验证结构"
        )
    if section_schema in PENDING_SCHEMAS:
        raise SchemaGateError(
            f"transfer_man schema={section_schema} 尚无真实样本验证，"
            "只允许只读发现，不允许写入事实库"
        )
    profile = PROFILES.get((build or "", section_schema))
    if profile is None:
        raise SchemaGateError(
            f"FM27 build={build!r} + schema={section_schema} 未登记，"
            "不得直接复用其他版本的结构定义"
        )
    return profile


def known_profiles() -> list[dict[str, object]]:
    """给报告/API 用的只读快照。"""

    return [
        {
            "build": profile.build,
            "section": profile.section,
            "schema": profile.section_schema,
            "verification": profile.verification,
            "verified_rows": profile.verified_rows,
            "verified_at": profile.verified_at,
            "offsets": dict(profile.offsets),
        }
        for profile in PROFILES.values()
    ]
