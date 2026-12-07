"""SQLAlchemy models for the ScoutMind core schema.

Design rules that the ingestion and analytics code rely on:

* ``players`` is the relatively stable identity of a person; ``player_instances`` is that person inside one FM save.
* ``player_snapshots`` is append-only. Re-importing the same observation never rewrites history.
* Every save-scoped row carries ``fm_save_id`` so a future multi-user build can isolate data by user and save.
* Money columns keep the game currency unit; ``currency`` records which currency a transfer used.
* Missing facts stay ``NULL``. Nothing here has a server-side default that could be mistaken for observed data.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .utils import utcnow


class Base(DeclarativeBase):
    """Declarative base for every ScoutMind table."""


class TimestampMixin:
    """Adds the two import timestamps used across operational tables."""

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class User(TimestampMixin, Base):
    """Local operator account. The MVP ships one implicit user but the column exists for isolation."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(128))


class FmSave(TimestampMixin, Base):
    """One Football Manager career save; every domain row belongs to exactly one."""

    __tablename__ = "fm_saves"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    game_version: Mapped[str | None] = mapped_column(String(64))
    game_build: Mapped[str | None] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 用户指定的主执教俱乐部。单一事实来源：所有 is_user_club 标记都由它派生。
    # 故意不加外键：clubs.fm_save_id 指向本表，两个方向都建外键会形成环，SQLite 无法建表/删表。
    # 归属校验由 ClubResolver.set_user_club 负责（必须属于同一存档）。
    user_club_id: Mapped[int | None] = mapped_column(Integer)
    # 本队是怎么定下来的：manual（你自己选的）/ payload（报文声明）/ None（未指定）。
    user_club_source: Mapped[str | None] = mapped_column(String(16))


class DataSource(TimestampMixin, Base):
    """Aggregated provenance per save and source kind, so the UI can show where records came from."""

    __tablename__ = "data_sources"
    __table_args__ = (UniqueConstraint("fm_save_id", "source", name="uq_data_source_save_kind"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    reader_version: Mapped[str | None] = mapped_column(String(32))
    game_build: Mapped[str | None] = mapped_column(String(64))
    record_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)


class ImportJob(TimestampMixin, Base):
    """One accepted scan payload. ``(fm_save_id, scan_id)`` is the idempotency key.

    ``scan_id`` alone is not unique: two different saves may legitimately receive a scan that happens
    to carry the same id (for example a reader restarted with a fixed id). Uniqueness is therefore
    scoped to the save, matching how the importer looks up duplicates.
    """

    __tablename__ = "import_jobs"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "scan_id", name="uq_import_jobs_save_scan"),
        # V3.2.7.3：同一存档内 operation_id 唯一。并发重放由数据库约束兜底，不能只靠先查后写。
        UniqueConstraint("fm_save_id", "operation_id", name="uq_import_jobs_save_operation"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    scan_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)
    reader_version: Mapped[str | None] = mapped_column(String(32))
    game_build: Mapped[str | None] = mapped_column(String(64))
    # V3.2.7.4：queued / running / cancel_requested / succeeded / partial / failed / rejected / cancelled
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False, index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    player_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    transfer_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    warnings_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    coverage_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    # V4.3.6：Deal Table 的真实读取状态与逐层计数。NULL 表示来源未报告，不能当作 0 条。
    transfer_read_status: Mapped[str | None] = mapped_column(String(32))
    transfer_counts_json: Mapped[str] = mapped_column(
        Text, default="{}", server_default="{}", nullable=False
    )
    raw_payload_path: Mapped[str | None] = mapped_column(String(512))
    checksum: Mapped[str | None] = mapped_column(String(64))
    # 存档身份/会话归属。故意不加外键：历史行为 NULL，且 SQLite 对新增外键需要重建整表，
    # 归属校验由导入服务负责（与 fm_saves.user_club_id 的无外键设计一致）。
    save_identity_id: Mapped[int | None] = mapped_column(Integer, index=True)
    save_session_id: Mapped[int | None] = mapped_column(Integer, index=True)
    # V3.2.7.3：一次导入操作的身份。operation_id 在存档内唯一，用于幂等与拒绝追溯。
    operation_id: Mapped[str | None] = mapped_column(String(64), index=True)
    # 任务创建时绑定的写入代次；与当前 save_write_gates.generation 不一致即视为旧任务。
    save_generation: Mapped[int | None] = mapped_column(Integer)
    # 写入被 fence 拒绝时的稳定原因码（write_fence_stale 等）；正常任务为 NULL。
    rejected_reason: Mapped[str | None] = mapped_column(String(64))
    # V3.2.7.4：每次请求（含幂等重放）递增，用于审计重试与冲突次数。
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    # 取消是状态转换：请求时间与终态时间分开记录，已提交的事务不可撤销。
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)

    rows: Mapped[list[ImportRow]] = relationship(back_populates="job", cascade="all, delete-orphan")


class ImportRow(TimestampMixin, Base):
    """A rejected or skipped row inside an import, kept for diagnostics and re-processing."""

    __tablename__ = "import_rows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    import_job_id: Mapped[int] = mapped_column(ForeignKey("import_jobs.id"), nullable=False, index=True)
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    entity: Mapped[str] = mapped_column(String(16), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[str | None] = mapped_column(Text)

    job: Mapped[ImportJob] = relationship(back_populates="rows")


class Club(TimestampMixin, Base):
    """A club inside one save, identified by the save-local UID when the scanner provides it."""

    __tablename__ = "clubs"
    __table_args__ = (UniqueConstraint("fm_save_id", "uid", name="uq_club_save_uid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    uid: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    nation: Mapped[str | None] = mapped_column(String(64))
    league: Mapped[str | None] = mapped_column(String(128))
    reputation: Mapped[int | None] = mapped_column(Integer)
    is_user_club: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 解析器补充：归一化名称用于合并"只有名字"和"带 ID"的两条记录；来源与可信度用于界面展示。
    normalized_name: Mapped[str | None] = mapped_column(String(128), index=True)
    source: Mapped[str | None] = mapped_column(String(32))
    confidence: Mapped[float | None] = mapped_column(Float)
    external_ids_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class Player(TimestampMixin, Base):
    """Stable person identity across saves. Never carries save-specific IDs."""

    __tablename__ = "players"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    normalized_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    # V4.3.6：姓名是可变展示属性，身份仍以 save_local_uid 为准。
    # name_zh 只来自游戏自身数据（渲染缓存 / 官方词表），没有可靠中文名时为 NULL；
    # name_status 记录当前展示名的来源状态（见协议 PLAYER_NAME_STATUSES）。
    name_zh: Mapped[str | None] = mapped_column(String(128))
    name_source: Mapped[str | None] = mapped_column(String(64))
    name_status: Mapped[str | None] = mapped_column(String(32))
    birth_date: Mapped[date | None] = mapped_column(Date)
    nationality: Mapped[str | None] = mapped_column(String(64))

    instances: Mapped[list[PlayerInstance]] = relationship(back_populates="player")


class PlayerInstance(TimestampMixin, Base):
    """A player as they exist inside one save. UIDs are save-local and may be reused by the game."""

    __tablename__ = "player_instances"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "save_local_uid", "uid_occurrence", name="uq_instance_save_uid"),
        Index("ix_instance_game_unique_id", "game_unique_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False, index=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    save_local_uid: Mapped[str] = mapped_column(String(64), nullable=False)
    uid_occurrence: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    game_unique_id: Mapped[str | None] = mapped_column(String(64))
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    position: Mapped[str | None] = mapped_column(String(16))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    # 最新快照引用（V3.3.2）：导入时维护，避免每次列表都聚合全部历史快照。
    # 普通整数而不是外键：player_snapshots 已外键指向本表，再建反向外键会形成循环约束。
    latest_snapshot_id: Mapped[int | None] = mapped_column(Integer, index=True)
    # V3.3.2-05.2：俱乐部关联来源与时间。只记录可验证的关联（payload / squad_csv /
    # snapshot_backfill / legacy），NULL 表示来源未知；不按姓名猜测。
    club_link_source: Mapped[str | None] = mapped_column(String(32))
    club_linked_at: Mapped[datetime | None] = mapped_column(DateTime)

    player: Mapped[Player] = relationship(back_populates="instances")


class IdentityMatch(TimestampMixin, Base):
    """Audit trail for how an incoming record was matched to a player identity."""

    __tablename__ = "identity_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False, index=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    strategy: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class IdentityConflict(TimestampMixin, Base):
    """一次无法安全合并的身份冲突，保留证据供人工复核。

    典型场景：同一个 save_local_uid 出现过不同出生日期，或缺少出生日期且姓名不同——这时不能猜测
    "是不是同一个人"，只能把两条记录都保留下来并记录冲突，等下一轮扫描或人工确认。
    """

    __tablename__ = "identity_conflicts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    save_local_uid: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(String(48), nullable=False)
    existing_player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), index=True)
    incoming_player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), index=True)
    existing_name: Mapped[str | None] = mapped_column(String(128))
    incoming_name: Mapped[str | None] = mapped_column(String(128))
    existing_birth_date: Mapped[date | None] = mapped_column(Date)
    incoming_birth_date: Mapped[date | None] = mapped_column(Date)
    resolution: Mapped[str] = mapped_column(String(32), default="kept_both", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="open", nullable=False, index=True)
    conflict_fields: Mapped[str | None] = mapped_column(String(128))
    confidence: Mapped[float | None] = mapped_column(Float)
    source_scan_id: Mapped[str | None] = mapped_column(String(64))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

    __table_args__ = (
        Index("ix_identity_conflicts_save_uid", "fm_save_id", "save_local_uid"),
    )


class IdentityConflictAction(TimestampMixin, Base):
    """人工复核身份冲突的操作审计（追加写，不更新、不删除）。"""

    __tablename__ = "identity_conflict_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conflict_id: Mapped[int] = mapped_column(ForeignKey("identity_conflicts.id"), nullable=False, index=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(String(512))
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

    __table_args__ = (Index("ix_conflict_actions_conflict", "conflict_id", "created_at"),)


class PlayerAttribute(TimestampMixin, Base):
    """Attribute dictionary. Values are the FM 1-20 scale unless the source says otherwise."""

    __tablename__ = "player_attributes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    name_zh: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(16), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class PlayerSnapshot(TimestampMixin, Base):
    """One observation of a player instance. Rows are appended, never updated in place."""

    __tablename__ = "player_snapshots"
    __table_args__ = (
        UniqueConstraint("player_instance_id", "observed_at", name="uq_snapshot_instance_time"),
        Index("ix_snapshot_instance_observed", "player_instance_id", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False)
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    game_date: Mapped[date | None] = mapped_column(Date)
    # V4.3.6：游戏日期的来源与验证状态。只有 verified 的行才代表可信世界日期；
    # 未验证候选（例如球队赛程里的比赛日期）保存在 game_date_candidate，绝不冒充 game_date。
    game_date_status: Mapped[str | None] = mapped_column(String(32))
    game_date_source: Mapped[str | None] = mapped_column(String(64))
    game_date_candidate: Mapped[date | None] = mapped_column(Date)
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    age: Mapped[int | None] = mapped_column(Integer)
    ca: Mapped[int | None] = mapped_column(Integer)
    pa: Mapped[int | None] = mapped_column(Integer)
    market_value: Mapped[int | None] = mapped_column(Integer)
    wage: Mapped[int | None] = mapped_column(Integer)
    contract_end: Mapped[date | None] = mapped_column(Date)
    # V4.3.6 Phase 3：合同分字段读取结果（JSON）。NULL 表示来源没有提供分字段合同数据；
    # 每个字段自带 value/status/source/reason，绝不因单个字段失败而整体作废。
    contract_fields_json: Mapped[str | None] = mapped_column(Text)
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"))
    # V3.3.2-05.2：来源直接提供的俱乐部引用（原始字符串），用于可验证回填与状态区分。
    # NULL 表示来源本次没有提供俱乐部字段——不能据此推断球员没有俱乐部。
    club_uid: Mapped[str | None] = mapped_column(String(128))
    position: Mapped[str | None] = mapped_column(String(16))
    minutes_played: Mapped[int | None] = mapped_column(Integer)
    appearances: Mapped[int | None] = mapped_column(Integer)
    goals: Mapped[int | None] = mapped_column(Integer)
    assists: Mapped[int | None] = mapped_column(Integer)
    # Profile facts some sources report directly. All nullable: absent stays unknown.
    height_cm: Mapped[int | None] = mapped_column(Integer)
    foot: Mapped[str | None] = mapped_column(String(8))
    world_reputation: Mapped[int | None] = mapped_column(Integer)
    data_completeness: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    reader_version: Mapped[str | None] = mapped_column(String(32))
    game_build: Mapped[str | None] = mapped_column(String(64))

    values: Mapped[list[PlayerAttributeValue]] = relationship(
        back_populates="snapshot", cascade="all, delete-orphan"
    )


class PlayerAttributeValue(TimestampMixin, Base):
    """A single attribute reading attached to one snapshot."""

    __tablename__ = "player_attribute_values"
    __table_args__ = (UniqueConstraint("player_snapshot_id", "attribute_id", name="uq_value_snapshot_attr"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_snapshot_id: Mapped[int] = mapped_column(ForeignKey("player_snapshots.id"), nullable=False, index=True)
    attribute_id: Mapped[int] = mapped_column(ForeignKey("player_attributes.id"), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)

    snapshot: Mapped[PlayerSnapshot] = relationship(back_populates="values")
    attribute: Mapped[PlayerAttribute] = relationship()


class Transfer(TimestampMixin, Base):
    """A historical transfer record. Only ``status='completed'`` rows enter price statistics."""

    __tablename__ = "transfer_history"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "source_record_id", name="uq_transfer_save_record"),
        Index("ix_transfer_save_date", "fm_save_id", "transfer_date"),
        Index("ix_transfer_save_season_status", "fm_save_id", "season", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False)
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id"), index=True)
    source_record_id: Mapped[str] = mapped_column(String(64), nullable=False)
    player_instance_id: Mapped[int | None] = mapped_column(ForeignKey("player_instances.id"), index=True)
    player_name: Mapped[str] = mapped_column(String(128), nullable=False)
    from_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    to_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    from_club_name: Mapped[str | None] = mapped_column(String(128))
    to_club_name: Mapped[str | None] = mapped_column(String(128))
    transfer_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    transfer_date: Mapped[date] = mapped_column(Date, nullable=False)
    season: Mapped[str | None] = mapped_column(String(16))
    currency: Mapped[str] = mapped_column(String(8), default="EUR", nullable=False)
    base_fee: Mapped[float | None] = mapped_column(Float)
    fee_paid: Mapped[float | None] = mapped_column(Float)
    addons_potential: Mapped[float | None] = mapped_column(Float)
    effective_fee: Mapped[float | None] = mapped_column(Float)
    player_age_at_transfer: Mapped[int | None] = mapped_column(Integer)
    player_ca_at_transfer: Mapped[int | None] = mapped_column(Integer)
    player_pa_at_transfer: Mapped[int | None] = mapped_column(Integer)
    contract_remaining_months: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    # 历史转会管道（SM-013）：官宣/生效日期、二转分成、工资分摊、来源与原始行。
    announcement_date: Mapped[date | None] = mapped_column(Date)
    effective_date: Mapped[date | None] = mapped_column(Date)
    sell_on_clause_pct: Mapped[float | None] = mapped_column(Float)
    wage_contribution: Mapped[float | None] = mapped_column(Float)
    loan_fee: Mapped[float | None] = mapped_column(Float)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_sources.id"), index=True)
    raw_payload_json: Mapped[str | None] = mapped_column(Text)
    # 原始金额字符串（SM-022）：解析后的金额与本值同时保留，便于审计。
    fee_raw: Mapped[str | None] = mapped_column(Text)
    addons_raw: Mapped[str | None] = mapped_column(Text)
    loan_fee_raw: Mapped[str | None] = mapped_column(Text)
    currency_original: Mapped[str | None] = mapped_column(String(16))
    # V4.5.3-R1：FM27 原始存档账本字段。UID 一律保存游戏原始值，不依赖姓名合并。
    player_uid: Mapped[str | None] = mapped_column(String(64), index=True)
    from_club_uid: Mapped[str | None] = mapped_column(String(64))
    to_club_uid: Mapped[str | None] = mapped_column(String(64))
    raw_status_code: Mapped[int | None] = mapped_column(Integer)
    record_kind: Mapped[int | None] = mapped_column(Integer)
    section_schema: Mapped[int | None] = mapped_column(Integer)
    game_date: Mapped[date | None] = mapped_column(Date)
    terms_status: Mapped[str | None] = mapped_column(String(24))
    verification_status: Mapped[str] = mapped_column(
        String(24), default="UNVERIFIED", nullable=False
    )
    learning_eligible: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    components: Mapped[list[TransferFeeComponent]] = relationship(
        back_populates="transfer", cascade="all, delete-orphan"
    )


class RawDealRecord(TimestampMixin, Base):
    """Reader 读到的原始 Deal 记录：逐条保留，解析失败也不丢弃。

    原始层与业务层分离：``transfer_history`` 只保存通过校验和身份映射的交易；
    这里的 ``read_status`` 说明该条原始记录目前处于 RAW / PARSED / REJECTED 哪一步。
    """

    __tablename__ = "raw_deal_records"
    __table_args__ = (
        Index("ix_raw_deal_save_scan", "fm_save_id", "scan_id"),
        Index("ix_raw_deal_job", "import_job_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False)
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id"))
    scan_id: Mapped[str | None] = mapped_column(String(64))
    record_index: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_json: Mapped[str] = mapped_column(Text, nullable=False)
    player_uid: Mapped[str | None] = mapped_column(String(64))
    from_club_uid: Mapped[str | None] = mapped_column(String(64))
    to_club_uid: Mapped[str | None] = mapped_column(String(64))
    status_raw: Mapped[str | None] = mapped_column(String(24))
    read_status: Mapped[str] = mapped_column(String(16), default="RAW", nullable=False)


class TransferSource(TimestampMixin, Base):
    """转会数据来源登记：名称、获取方式、许可与是否支持历史交易。"""

    __tablename__ = "transfer_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    license: Mapped[str | None] = mapped_column(String(128))
    supports_history: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)


class TransferImportRun(TimestampMixin, Base):
    """一次历史转会导入的批次报告（行数、导入、重复、拒绝、原始哈希）。"""

    __tablename__ = "transfer_import_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("transfer_sources.id"), nullable=False, index=True)
    source_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    content_sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    total_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    imported: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicates: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rejected: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    report_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="completed", nullable=False)


class TransferFeeComponent(TimestampMixin, Base):
    """A fee component such as an installment, add-on or sell-on clause."""

    __tablename__ = "transfer_fee_components"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transfer_id: Mapped[int] = mapped_column(ForeignKey("transfer_history.id"), nullable=False, index=True)
    component_type: Mapped[str] = mapped_column(String(24), nullable=False)
    amount: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date)
    condition: Mapped[str | None] = mapped_column(String(256))
    # V3.3.2-05：条款级来源与付款计划；NULL 表示导入文件/来源未提供。
    source: Mapped[str | None] = mapped_column(String(32))
    confidence: Mapped[float | None] = mapped_column(Float)
    payment_schedule: Mapped[str | None] = mapped_column(Text)

    transfer: Mapped[Transfer] = relationship(back_populates="components")


class ClubTransferAmountMonth(TimestampMixin, Base):
    """V6.2 历史数据源：俱乐部月度净转会额（聚合口径，非逐笔成交价）。

    ``net_transfers`` 等金额列是存档基础货币的整数单位；正数表示净支出。
    字段未知时为 ``NULL``，绝不写 0 冒充已知金额。
    """

    __tablename__ = "club_transfer_amount_months"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "source_record_id", name="uq_club_finance_save_record"),
        Index("ix_club_finance_save_month", "fm_save_id", "month"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False)
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    club_uid: Mapped[str | None] = mapped_column(String(64), index=True)
    club_name: Mapped[str | None] = mapped_column(String(128))
    month: Mapped[date] = mapped_column(Date, nullable=False)
    net_transfers: Mapped[int | None] = mapped_column(BigInteger)
    balance: Mapped[int | None] = mapped_column(BigInteger)
    income_excluding_transfers: Mapped[int | None] = mapped_column(BigInteger)
    expenditure_excluding_transfers: Mapped[int | None] = mapped_column(BigInteger)
    total_income: Mapped[int | None] = mapped_column(BigInteger)
    total_expenditure: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    granularity: Mapped[str] = mapped_column(String(16), default="AGGREGATE", nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_payload_hash: Mapped[str | None] = mapped_column(String(64))
    verification_status: Mapped[str] = mapped_column(
        String(24), default="UNVERIFIED", nullable=False
    )
    game_date: Mapped[date | None] = mapped_column(Date)
    raw_payload_json: Mapped[str | None] = mapped_column(Text)


class PlayerSeasonClub(TimestampMixin, Base):
    """V6.2 历史数据源：球员逐赛季所属俱乐部（无逐笔日期/卖方/费用）。

    只证明「球员某赛季在该俱乐部」，不得升级为已完成的付费转会。
    """

    __tablename__ = "player_season_club_history"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "source_record_id", name="uq_player_season_save_record"),
        Index("ix_player_season_save_season", "fm_save_id", "season_year"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False)
    player_uid: Mapped[str | None] = mapped_column(String(64), index=True)
    player_name: Mapped[str | None] = mapped_column(String(128))
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    club_uid: Mapped[str | None] = mapped_column(String(64))
    club_name: Mapped[str | None] = mapped_column(String(128))
    season_year: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_payload_hash: Mapped[str | None] = mapped_column(String(64))
    verification_status: Mapped[str] = mapped_column(
        String(24), default="UNVERIFIED", nullable=False
    )
    game_date: Mapped[date | None] = mapped_column(Date)
    raw_payload_json: Mapped[str | None] = mapped_column(Text)


class RawTransferObservation(TimestampMixin, Base):
    """V6.3 永久原始交易观测账本（追加式，永不覆盖）。

    每读到一笔原始交易（任何生命周期状态）就快照一条，``observation_key`` 由
    ``source_type|source_record_id|transfer_status|raw_payload_hash`` 生成；同一状态
    的同一笔交易重复扫描不会重复入库，但状态变化会产生新快照，从而在 FM27 清空
    历史账本前把证据永久留在 ScoutMind 自己的数据库里。
    """

    __tablename__ = "raw_transfer_observations"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "observation_key", name="uq_raw_obs_save_key"),
        Index("ix_raw_obs_save_record", "fm_save_id", "source_record_id"),
        Index("ix_raw_obs_save_status", "fm_save_id", "transfer_status"),
        Index("ix_raw_obs_save_observed", "fm_save_id", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False)
    save_scope_key: Mapped[str | None] = mapped_column(String(64), index=True)
    observation_key: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    raw_payload_hash: Mapped[str | None] = mapped_column(String(64))
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    game_date: Mapped[date | None] = mapped_column(Date)
    game_version: Mapped[str | None] = mapped_column(String(64))
    player_uid: Mapped[str | None] = mapped_column(String(64))
    buyer_club_uid: Mapped[str | None] = mapped_column(String(64))
    seller_club_uid: Mapped[str | None] = mapped_column(String(64))
    transfer_type: Mapped[str | None] = mapped_column(String(24))
    transfer_status: Mapped[str] = mapped_column(String(24), nullable=False)
    source_confidence: Mapped[float | None] = mapped_column(Float)
    verification_status: Mapped[str] = mapped_column(
        String(24), default="UNVERIFIED", nullable=False
    )
    # ---- V6.5.1 无损原始证据 ----
    section_name: Mapped[str | None] = mapped_column(String(64))
    row_ordinal: Mapped[int | None] = mapped_column(Integer)
    row_offset: Mapped[int | None] = mapped_column(BigInteger)
    row_length: Mapped[int | None] = mapped_column(Integer)
    #: 原始行字节（Base64），可用 ``base64.b64decode`` 无损还原。
    row_bytes_b64: Mapped[str | None] = mapped_column(Text)
    row_schema: Mapped[int | None] = mapped_column(Integer)
    clause_block_b64: Mapped[str | None] = mapped_column(Text)
    clause_block_offset: Mapped[int | None] = mapped_column(Integer)
    clause_block_length: Mapped[int | None] = mapped_column(Integer)
    clause_block_hash: Mapped[str | None] = mapped_column(String(64))
    parser_version: Mapped[str | None] = mapped_column(String(32))
    reprocess_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_reprocessed_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_reprocess_status: Mapped[str | None] = mapped_column(String(24))


class TransferReprocessRun(TimestampMixin, Base):
    """V6.5.1：每次「从永久账本重新解析」的审计记录（新旧结果并存，不覆盖原始证据）。"""

    __tablename__ = "transfer_reprocess_runs"
    __table_args__ = (
        Index("ix_reprocess_save_obs", "fm_save_id", "observation_id"),
        Index("ix_reprocess_save_time", "fm_save_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False)
    observation_id: Mapped[int | None] = mapped_column(
        ForeignKey("raw_transfer_observations.id")
    )
    source_record_id: Mapped[str | None] = mapped_column(String(64))
    parser_version: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    row_sha256: Mapped[str | None] = mapped_column(String(64))
    fee_raw: Mapped[int | None] = mapped_column(BigInteger)
    fee_state: Mapped[str | None] = mapped_column(String(24))
    terms_status: Mapped[str | None] = mapped_column(String(32))
    clause_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    result_json: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)


class CaptureHealth(TimestampMixin, Base):
    """V6.3 采集健康状态：每个存档一行，记录最近扫描/成功时间与各计数。

    采集服务停止时 ``last_scan_at`` 会变旧、``scan_health`` 变 ``STALE``，据此提示用户。
    """

    __tablename__ = "capture_health"
    __table_args__ = (UniqueConstraint("fm_save_id", name="uq_capture_health_save"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    save_scope_key: Mapped[str | None] = mapped_column(String(64))
    current_save_id: Mapped[str | None] = mapped_column(String(64))
    last_scan_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    game_date: Mapped[date | None] = mapped_column(Date)
    discovered_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    saved_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parse_failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source_gap_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    #: V6.4：本轮增量明细与累计对账（读取数 = 新增 + 已存在 + 隔离 + 失败）。
    incremental_discovered_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    incremental_created_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    incremental_existing_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    incremental_isolated_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    incremental_failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cumulative_saved_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cumulative_completed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    no_id_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    write_failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    monitor_status: Mapped[str] = mapped_column(
        String(16), default="UNKNOWN", server_default="UNKNOWN", nullable=False
    )
    scan_health: Mapped[str] = mapped_column(
        String(16), default="UNKNOWN", server_default="UNKNOWN", nullable=False
    )
    last_error: Mapped[str | None] = mapped_column(Text)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime)


class Watchlist(TimestampMixin, Base):
    """A named watchlist; the default one is created lazily per save."""

    __tablename__ = "watchlists"
    __table_args__ = (UniqueConstraint("user_id", "fm_save_id", "name", name="uq_watchlist_scope"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), default="默认关注", nullable=False)


class WatchlistItem(TimestampMixin, Base):
    """A followed player instance, optionally tagged for a development workflow."""

    __tablename__ = "watchlist_items"
    __table_args__ = (UniqueConstraint("watchlist_id", "player_instance_id", name="uq_watchlist_instance"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    watchlist_id: Mapped[int] = mapped_column(ForeignKey("watchlists.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    tag: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(String(512))
    # 关注状态：watching / preparing / paused / done；只描述用户的工作流，不参与任何能力计算。
    status: Mapped[str] = mapped_column(String(16), default="watching", server_default="watching", nullable=False)
    source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)


class WatchRule(TimestampMixin, Base):
    """Automatic watchlist rule, e.g. "under 21 with PA above 150"."""

    __tablename__ = "watch_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    watchlist_id: Mapped[int] = mapped_column(ForeignKey("watchlists.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_type: Mapped[str] = mapped_column(String(32), nullable=False)
    conditions_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Alert(TimestampMixin, Base):
    """A generated, user-facing notification tied to one save and player."""

    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "player_instance_id", "alert_type", "title", name="uq_alert_identity"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int | None] = mapped_column(ForeignKey("player_instances.id"), index=True)
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(8), default="info", nullable=False)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)


class PlayerValuation(TimestampMixin, Base):
    """A stored valuation result so a past answer can be reproduced and audited."""

    __tablename__ = "player_valuations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    as_of: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    method: Mapped[str] = mapped_column(String(48), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(32), nullable=False)
    low: Mapped[float | None] = mapped_column(Float)
    mid: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    sample_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), default="low", nullable=False)
    insufficient_sample: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class ScoreTemplateVersion(TimestampMixin, Base):
    """A versioned role template. Scores are only comparable inside one template version."""

    __tablename__ = "score_template_versions"
    __table_args__ = (UniqueConstraint("key", "version", name="uq_template_key_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    position_group: Mapped[str] = mapped_column(String(8), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    weights_json: Mapped[str] = mapped_column(Text, nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(32), default="role-score-1", nullable=False)


class PlayerScore(TimestampMixin, Base):
    """A computed role score with its component breakdown, kept for explainability."""

    __tablename__ = "player_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    role_key: Mapped[str] = mapped_column(String(64), nullable=False)
    template_version: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    coverage: Mapped[float] = mapped_column(Float, nullable=False)
    components_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)


class TacticalProfile(TimestampMixin, Base):
    """A named squad-score weight profile.

    The six components (coverage, depth, age, tactical fit, wage health, potential) are the same formula for every
    profile; only their weights differ, so two profiles never change what a dimension measures.
    """

    __tablename__ = "tactical_profiles"
    __table_args__ = (UniqueConstraint("fm_save_id", "key", name="uq_tactical_profile_save_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(String(256))
    weight_coverage: Mapped[float] = mapped_column(Float, default=0.25, nullable=False)
    weight_depth: Mapped[float] = mapped_column(Float, default=0.20, nullable=False)
    weight_age: Mapped[float] = mapped_column(Float, default=0.15, nullable=False)
    weight_fit: Mapped[float] = mapped_column(Float, default=0.15, nullable=False)
    weight_wage: Mapped[float] = mapped_column(Float, default=0.15, nullable=False)
    weight_potential: Mapped[float] = mapped_column(Float, default=0.10, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class PlayerAvailability(TimestampMixin, Base):
    """One observation of a player's availability: listing flags, injury and loan ownership.

    Three-valued on purpose. ``None`` means the source did not report the field, ``True``/``False`` are observations.
    Injury proneness is a player attribute and never implies the player is currently injured; a missing injury
    record never means "fit".
    """

    __tablename__ = "player_availability"
    __table_args__ = (
        UniqueConstraint("player_instance_id", "observed_at", name="uq_availability_instance_time"),
        Index("ix_availability_instance_time", "player_instance_id", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    game_date: Mapped[date | None] = mapped_column(Date)
    game_date_status: Mapped[str | None] = mapped_column(String(32))
    game_date_source: Mapped[str | None] = mapped_column(String(64))
    game_date_candidate: Mapped[date | None] = mapped_column(Date)
    listed: Mapped[bool | None] = mapped_column(Boolean)
    loan_listed: Mapped[bool | None] = mapped_column(Boolean)
    not_for_sale: Mapped[bool | None] = mapped_column(Boolean)
    set_for_release: Mapped[bool | None] = mapped_column(Boolean)
    injury_proneness: Mapped[int | None] = mapped_column(Integer)
    injured: Mapped[bool | None] = mapped_column(Boolean)
    injury_start_date: Mapped[date | None] = mapped_column(Date)
    expected_return_date: Mapped[date | None] = mapped_column(Date)
    injury_note: Mapped[str | None] = mapped_column(String(256))
    parent_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    loan_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    team_type: Mapped[str | None] = mapped_column(String(16))
    agreed_to_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"))
    agreed_transfer_date: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    reader_version: Mapped[str | None] = mapped_column(String(32))
    game_build: Mapped[str | None] = mapped_column(String(64))


class LoanRecord(TimestampMixin, Base):
    """A loan relationship: who owns the player, who plays him, and whether a purchase clause exists.

    Purchase option and obligation are three-valued: a source that does not expose the clause leaves them NULL and
    callers must show "unknown", never "no clause".
    """

    __tablename__ = "loan_records"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "source_record_id", name="uq_loan_save_record"),
        Index("ix_loan_instance", "player_instance_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id"), index=True)
    source_record_id: Mapped[str] = mapped_column(String(64), nullable=False)
    player_instance_id: Mapped[int | None] = mapped_column(ForeignKey("player_instances.id"), index=True)
    parent_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    loan_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    parent_club_name: Mapped[str | None] = mapped_column(String(128))
    loan_club_name: Mapped[str | None] = mapped_column(String(128))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    has_option: Mapped[bool | None] = mapped_column(Boolean)
    has_obligation: Mapped[bool | None] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(16), default="unknown", nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    reader_version: Mapped[str | None] = mapped_column(String(32))
    game_build: Mapped[str | None] = mapped_column(String(64))
    # V3.3.2-05：只有来源真实提供时才写；NULL 表示未知，不是 0。
    loan_fee: Mapped[float | None] = mapped_column(Float)
    wage_contribution_amount: Mapped[float | None] = mapped_column(Float)
    wage_contribution_pct: Mapped[float | None] = mapped_column(Float)
    buy_option_fee: Mapped[float | None] = mapped_column(Float)
    buy_obligation_fee: Mapped[float | None] = mapped_column(Float)
    option_status: Mapped[str | None] = mapped_column(String(16))
    confidence: Mapped[float | None] = mapped_column(Float)


class TransferCandidate(TimestampMixin, Base):
    """A club change found by diffing two snapshots.

    This is a candidate event, not a completed transfer. It must be confirmed (against a transfer channel) or
    dismissed before it may influence any statistic.
    """

    __tablename__ = "transfer_candidates"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id", "player_instance_id", "to_club_id", "detected_at", name="uq_candidate_change"
        ),
        Index("ix_candidate_save_status", "fm_save_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    from_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"))
    to_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"))
    kind: Mapped[str] = mapped_column(String(16), default="unknown", nullable=False)
    previous_observed_at: Mapped[datetime | None] = mapped_column(DateTime)
    detected_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="candidate", nullable=False)
    confirmed_transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_history.id"))
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class SquadAssignment(TimestampMixin, Base):
    """CSV / 手动导入的阵容归属：谁在哪个俱乐部、属于哪个梯队、是否租借。

    与 ``player_availability`` 分开：那个表描述"数据源观测到的状态"，本表描述"用户/文件声明的阵容归属"。
    两者都不允许在没有依据时把球员算成自由球员。
    """

    __tablename__ = "squad_assignments"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "player_instance_id", "source", name="uq_assignment_player_source"),
        Index("ix_assignment_save_club", "fm_save_id", "club_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id"), index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    club_name_raw: Mapped[str | None] = mapped_column(String(128))
    squad_type: Mapped[str] = mapped_column(String(16), default="unknown", nullable=False)
    loan_status: Mapped[str] = mapped_column(String(16), default="unknown", nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    raw_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class PlayerStatistic(TimestampMixin, Base):
    """Season or match aggregate performance of one player instance.

    Every column is nullable: a scanner that does not expose expected goals must leave ``xg`` NULL rather than 0,
    so performance screens can tell "zero" from "not read".
    """

    __tablename__ = "player_statistics"
    __table_args__ = (
        UniqueConstraint("player_instance_id", "scope", "period", name="uq_player_stat_period"),
        Index("ix_player_stat_instance_scope", "player_instance_id", "scope"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id"), index=True)
    scope: Mapped[str] = mapped_column(String(16), default="season", nullable=False)
    period: Mapped[str] = mapped_column(String(32), nullable=False)
    competition: Mapped[str | None] = mapped_column(String(128))
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    appearances: Mapped[int | None] = mapped_column(Integer)
    starts: Mapped[int | None] = mapped_column(Integer)
    minutes_played: Mapped[int | None] = mapped_column(Integer)
    goals: Mapped[int | None] = mapped_column(Integer)
    assists: Mapped[int | None] = mapped_column(Integer)
    shots: Mapped[int | None] = mapped_column(Integer)
    shots_on_target: Mapped[int | None] = mapped_column(Integer)
    xg: Mapped[float | None] = mapped_column(Float)
    key_passes: Mapped[int | None] = mapped_column(Integer)
    passes_attempted: Mapped[int | None] = mapped_column(Integer)
    passes_completed: Mapped[int | None] = mapped_column(Integer)
    dribbles: Mapped[int | None] = mapped_column(Integer)
    tackles: Mapped[int | None] = mapped_column(Integer)
    interceptions: Mapped[int | None] = mapped_column(Integer)
    clearances: Mapped[int | None] = mapped_column(Integer)
    aerials_won: Mapped[int | None] = mapped_column(Integer)
    saves: Mapped[int | None] = mapped_column(Integer)
    conceded: Mapped[int | None] = mapped_column(Integer)
    clean_sheets: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    reader_version: Mapped[str | None] = mapped_column(String(32))


class ScoutingReport(TimestampMixin, Base):
    """A generated report. ``payload_json`` is the whole answer so it can be replayed without recomputation."""

    __tablename__ = "scouting_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int | None] = mapped_column(ForeignKey("player_instances.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    method: Mapped[str] = mapped_column(String(64), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    reliability_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class RecruitmentShortlist(TimestampMixin, Base):
    """One generated shortlist for a position or role, with the criteria that produced it."""

    __tablename__ = "recruitment_shortlists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    position_code: Mapped[str | None] = mapped_column(String(16))
    role_key: Mapped[str | None] = mapped_column(String(64))
    budget: Mapped[int | None] = mapped_column(Integer)
    criteria_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    items: Mapped[list[RecruitmentShortlistItem]] = relationship(
        back_populates="shortlist", cascade="all, delete-orphan"
    )


class RecruitmentShortlistItem(TimestampMixin, Base):
    """A ranked candidate inside one shortlist with the score breakdown that produced the rank."""

    __tablename__ = "recruitment_shortlist_items"
    __table_args__ = (UniqueConstraint("shortlist_id", "player_instance_id", name="uq_shortlist_instance"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shortlist_id: Mapped[int] = mapped_column(
        ForeignKey("recruitment_shortlists.id"), nullable=False, index=True
    )
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[float | None] = mapped_column(Float)
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

    shortlist: Mapped[RecruitmentShortlist] = relationship(back_populates="items")


class AiReport(TimestampMixin, Base):
    """One persisted AI Sporting Director answer with its citations and reliability split."""

    __tablename__ = "ai_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("agent_conversations.id"), index=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    reliability_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    citations_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    tool_calls_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)


class ReaderCompatibility(TimestampMixin, Base):
    """Known-good FM27 build / plugin combinations for the external reader."""

    __tablename__ = "reader_compatibility"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    app_id: Mapped[str | None] = mapped_column(String(32))
    build_id: Mapped[str | None] = mapped_column(String(32))
    plugin_version: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(512))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)


class AlgorithmVersion(TimestampMixin, Base):
    """Registered algorithm identifiers so reports can name the exact computation used."""

    __tablename__ = "algorithm_versions"
    __table_args__ = (UniqueConstraint("key", "version", name="uq_algorithm_key_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(48), nullable=False)
    version: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str | None] = mapped_column(String(512))


class AgentConversation(TimestampMixin, Base):
    """A decision-support conversation scoped to one save."""

    __tablename__ = "agent_conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(128), default="新的分析", nullable=False)

    messages: Mapped[list[AgentMessage]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan"
    )


class AgentMessage(TimestampMixin, Base):
    """One user question or assistant answer, including the tool calls behind it."""

    __tablename__ = "agent_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("agent_conversations.id"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    answer_json: Mapped[str | None] = mapped_column(Text)
    tool_calls_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    conversation: Mapped[AgentConversation] = relationship(back_populates="messages")


class AgentTask(TimestampMixin, Base):
    """V3.3.3-01：一次可恢复、可审计的 Agent 任务（LangGraph 运行单元）。

    ``id``/``thread_id`` 由服务端生成，模型与前端都不参与；``save_generation`` 在创建时绑定，
    与 ``save_write_gates.generation`` 不一致时任务不再允许写操作。
    """

    __tablename__ = "agent_tasks"
    __table_args__ = (
        Index("ix_agent_tasks_save_created", "fm_save_id", "created_at"),
        Index("ix_agent_tasks_status", "status"),
        Index("ix_agent_tasks_context", "fm_save_id", "context_version"),
        Index("ix_agent_tasks_save_status", "fm_save_id", "status"),
        UniqueConstraint("thread_id", name="uq_agent_tasks_thread"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    thread_id: Mapped[str] = mapped_column(String(36), nullable=False)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("agent_conversations.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False)
    save_generation: Mapped[int | None] = mapped_column(Integer)
    # V4.3.2 Phase 1.3：任务创建时绑定的俱乐部上下文；切换后旧任务必须失效，
    # 不能成为新俱乐部的最新结论。这里保留软引用，避免与 clubs 形成循环外键。
    club_id: Mapped[int | None] = mapped_column(Integer)
    career_spell_id: Mapped[int | None] = mapped_column(Integer)
    context_version: Mapped[str | None] = mapped_column(String(64))
    data_version: Mapped[str | None] = mapped_column(String(64))
    manager_identity_status: Mapped[str | None] = mapped_column(String(32))
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)
    user_goal: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="queued", nullable=False)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_step: Mapped[str | None] = mapped_column(String(64))
    final_result_json: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_summary: Mapped[str | None] = mapped_column(Text)
    provider_id: Mapped[str | None] = mapped_column(String(32))
    model_id: Mapped[str | None] = mapped_column(String(64))
    mode: Mapped[str | None] = mapped_column(String(24))
    step_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tool_call_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class AgentTaskEvent(Base):
    """任务事件流：任务内 ``seq`` 严格递增，供 SSE/轮询游标重放。"""

    __tablename__ = "agent_task_events"
    __table_args__ = (
        UniqueConstraint("task_id", "seq", name="uq_agent_task_event_seq"),
        Index("ix_agent_task_events_task_seq", "task_id", "seq"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("agent_tasks.id"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class AgentApproval(TimestampMixin, Base):
    """人机协作确认：一次性、带载荷哈希、存档代次与过期时间。"""

    __tablename__ = "agent_approvals"
    __table_args__ = (Index("ix_agent_approvals_task_status", "task_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("agent_tasks.id"), nullable=False)
    approval_type: Mapped[str] = mapped_column(String(24), nullable=False)
    operation_type: Mapped[str] = mapped_column(String(48), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False)
    save_generation: Mapped[int | None] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime)

class FieldEvidenceSample(TimestampMixin, Base):
    """One captured field sample, scoped to a save and player instance.

    Repeated captures of the same (save, instance, field, observed_at) are idempotent.
    Simulated samples can never be stored as Verified.
    """

    __tablename__ = "field_evidence_samples"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id", "player_instance_id", "field_id", "observed_at",
            name="uq_field_evidence_save_instance_field_time",
        ),
        Index("ix_field_evidence_save_status", "fm_save_id", "validation_status"),
        Index("ix_field_evidence_save_field", "fm_save_id", "field_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    field_id: Mapped[str] = mapped_column(String(64), nullable=False)
    object_type: Mapped[str] = mapped_column(String(32), nullable=False)
    raw_value: Mapped[str | None] = mapped_column(Text)
    expected_value: Mapped[str | None] = mapped_column(Text)
    game_build: Mapped[str | None] = mapped_column(String(64))
    plugin_version: Mapped[str | None] = mapped_column(String(32))
    layout_version: Mapped[str | None] = mapped_column(String(32))
    game_date: Mapped[date | None] = mapped_column(Date)
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    evidence_source: Mapped[str] = mapped_column(String(32), nullable=False)
    validation_status: Mapped[str] = mapped_column(String(16), nullable=False)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

class PlayerObservationCanonical(TimestampMixin, Base):
    """Canonical choice for one (player instance, game date), without deleting raw snapshots.

    Identical duplicates resolve to the latest observation. Content differences stay
    ``needs_review`` and keep every raw snapshot; no canonical id is fabricated.
    """

    __tablename__ = "player_observation_canonicals"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id", "player_instance_id", "game_date",
            name="uq_canonical_save_instance_game_date",
        ),
        Index("ix_canonical_save_status", "fm_save_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    game_date: Mapped[date] = mapped_column(Date, nullable=False)
    canonical_snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("player_snapshots.id"))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    conflict: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    snapshot_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    distinct_content_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    conflict_types_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    changed_fields_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)


class PlayerObservationCanonicalAction(TimestampMixin, Base):
    """Append-only audit record for a manual canonical decision."""

    __tablename__ = "player_observation_canonical_actions"
    __table_args__ = (
        Index("ix_canonical_action_save_canonical", "fm_save_id", "canonical_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canonical_id: Mapped[int] = mapped_column(ForeignKey("player_observation_canonicals.id"), nullable=False, index=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False)
    game_date: Mapped[date] = mapped_column(Date, nullable=False)
    reviewer_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    selected_snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("player_snapshots.id"))
    previous_status: Mapped[str | None] = mapped_column(String(24))
    new_status: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(String(512), nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class CaptureRun(TimestampMixin, Base):
    """One automatic capture attempt for a save/game-date scope.

    The formal row for a game date is revision 0; supplemental scans use revision > 0 and never
    overwrite it. Failures/attempts remain as history, not as snapshots.
    """

    __tablename__ = "capture_runs"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id", "game_date", "reader_version", "scan_scope", "revision",
            name="uq_capture_save_date_reader_scope_revision",
        ),
        Index("ix_capture_save_status", "fm_save_id", "status"),
        Index("ix_capture_save_date", "fm_save_id", "game_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    game_date: Mapped[date | None] = mapped_column(Date)
    reader_version: Mapped[str | None] = mapped_column(String(32))
    game_build: Mapped[str | None] = mapped_column(String(64))
    scan_scope: Mapped[str] = mapped_column(String(32), default="players", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="monitoring", nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime)
    scan_id: Mapped[str | None] = mapped_column(String(64))
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id"))
    supplemental: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

    # 游戏日期的来源与可信度：没有经过真实内存读取验证的日期不能标成 verified。
    date_source: Mapped[str | None] = mapped_column(String(32))
    date_confidence: Mapped[str | None] = mapped_column(String(16))
    date_read_status: Mapped[str | None] = mapped_column(String(24))
    # 存档身份/会话归属；历史行为 NULL。无外键的理由与 ImportJob 相同。
    save_identity_id: Mapped[int | None] = mapped_column(Integer, index=True)
    save_session_id: Mapped[int | None] = mapped_column(Integer, index=True)


class TransferEventCandidate(TimestampMixin, Base):
    """An observed club change; never promoted to a paid transfer without explicit evidence."""

    __tablename__ = "transfer_event_candidates"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id", "player_instance_id", "from_club_id", "to_club_id", "game_date",
            name="uq_transfer_event_save_player_clubs_date",
        ),
        Index("ix_transfer_event_save_status", "fm_save_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(32), default="unknown_pending_verification", nullable=False)
    from_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"))
    to_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"))
    game_date: Mapped[date] = mapped_column(Date, nullable=False)
    evidence_level: Mapped[str] = mapped_column(String(24), default="Unverified", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    linked_transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_history.id"))
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class UnresolvedPlayerCandidate(TimestampMixin, Base):
    """A player an upstream source could not identify, kept as a candidate instead of a fake identity.

    The row never participates in canonical observations, valuations, squad analysis or scouting until a
    human resolves it. ``candidate_key`` scopes correlation to one save: it comes from a stable upstream
    identity when one exists, otherwise it is unique per observation, so two sentinel rows from the same
    scan stay two candidates. Name, birth date and the sentinel value are evidence, never keys.
    """

    __tablename__ = "unresolved_player_candidates"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "candidate_key", name="uq_unresolved_candidate_save_key"),
        Index("ix_unresolved_candidate_save_status", "fm_save_id", "status"),
        Index("ix_unresolved_candidate_save_name", "fm_save_id", "normalized_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    candidate_key: Mapped[str] = mapped_column(String(160), nullable=False)
    # stable_id: a verified stable upstream identity; observation: this candidate is one observation only.
    source_identity_kind: Mapped[str] = mapped_column(String(24), default="observation", nullable=False)
    source_identity_value: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(128), nullable=False)
    birth_date: Mapped[date | None] = mapped_column(Date)
    nationality: Mapped[str | None] = mapped_column(String(64))
    position: Mapped[str | None] = mapped_column(String(16))
    # Upstream identity evidence, kept verbatim for review.
    raw_uid: Mapped[str | None] = mapped_column(String(64))
    uid_status: Mapped[str] = mapped_column(String(16), nullable=False)
    uid_reason: Mapped[str | None] = mapped_column(String(64))
    # Derived cache for list filters and sorting. ``unresolved_player_observations`` stays the source of truth;
    # only the importer writes these columns.
    observation_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    latest_ca: Mapped[int | None] = mapped_column(Integer)
    latest_pa: Mapped[int | None] = mapped_column(Integer)
    resolution_method: Mapped[str | None] = mapped_column(String(32))
    resolved_player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), index=True)
    resolved_player_instance_id: Mapped[int | None] = mapped_column(ForeignKey("player_instances.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime)
    dismissed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    dismiss_reason: Mapped[str | None] = mapped_column(String(256))
    evidence_summary_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

    observations: Mapped[list[UnresolvedPlayerObservation]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )


class UnresolvedPlayerObservation(TimestampMixin, Base):
    """One raw observation of an unidentified player inside one scan.

    ``(fm_save_id, scan_id, row_index)`` is the idempotency key: re-importing the same scan never duplicates
    an observation. Candidate correlation is not implied by the key; see
    :class:`UnresolvedPlayerCandidate`.
    """

    __tablename__ = "unresolved_player_observations"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "scan_id", "row_index", name="uq_unresolved_observation_scan_row"),
        Index("ix_unresolved_observation_candidate", "candidate_id", "observed_at"),
        Index("ix_unresolved_observation_save_scan", "fm_save_id", "scan_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    candidate_id: Mapped[int] = mapped_column(
        ForeignKey("unresolved_player_candidates.id"), nullable=False, index=True
    )
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id"), index=True)
    scan_id: Mapped[str] = mapped_column(String(64), nullable=False)
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    game_date: Mapped[date | None] = mapped_column(Date)
    raw_uid: Mapped[str | None] = mapped_column(String(64))
    uid_status: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    birth_date: Mapped[date | None] = mapped_column(Date)
    nationality: Mapped[str | None] = mapped_column(String(64))
    position: Mapped[str | None] = mapped_column(String(16))
    ca: Mapped[int | None] = mapped_column(Integer)
    pa: Mapped[int | None] = mapped_column(Integer)
    club_name: Mapped[str | None] = mapped_column(String(128))
    contract_end: Mapped[date | None] = mapped_column(Date)
    raw_evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    candidate: Mapped[UnresolvedPlayerCandidate] = relationship(back_populates="observations")


class UnresolvedPlayerAction(Base):
    """Append-only audit record for one manual decision on an unresolved candidate.

    The table deliberately has no ``updated_at``; the model refuses updates and deletes, so a decision
    can be superseded by a later row but never rewritten.
    """

    __tablename__ = "unresolved_player_actions"
    __table_args__ = (Index("ix_unresolved_action_candidate", "candidate_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    candidate_id: Mapped[int] = mapped_column(
        ForeignKey("unresolved_player_candidates.id"), nullable=False, index=True
    )
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(16))
    new_status: Mapped[str] = mapped_column(String(16), nullable=False)
    target_player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    note: Mapped[str | None] = mapped_column(String(512))
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


@event.listens_for(UnresolvedPlayerAction, "before_update")
@event.listens_for(UnresolvedPlayerAction, "before_delete")
def _reject_unresolved_action_rewrite(*_args: object) -> None:
    """Audit rows are immutable: a wrong decision is corrected by appending, never by editing."""
    raise ValueError("unresolved_player_actions 是不可覆盖的审计表：禁止更新或删除")


class SaveIdentity(TimestampMixin, Base):
    """一个存档的长期身份。

    ``identity_fingerprint`` 只由强证据（游戏内 Save ID / 世界 ID / 存档文件稳定元数据）生成；
    经理、俱乐部、日期、进程等第三优先级证据不进入指纹。历史存档以
    ``identity_status='unknown'`` + ``LEGACY_UNVERIFIED`` 证据标记，绝不冒充已验证。
    """

    __tablename__ = "save_identities"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id", "identity_version", "identity_fingerprint",
            name="uq_save_identity_save_version_fingerprint",
        ),
        Index("ix_save_identity_status", "identity_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # 发现阶段可能还没有对应存档；故意不加外键（理由与 fm_saves.user_club_id 相同）。
    fm_save_id: Mapped[int | None] = mapped_column(Integer, index=True)
    identity_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    identity_status: Mapped[str] = mapped_column(String(24), default="unknown", nullable=False)
    identity_confidence: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    identity_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    identity_kind: Mapped[str] = mapped_column(String(32), default="unresolved", nullable=False)
    game_build: Mapped[str | None] = mapped_column(String(64))
    plugin_version: Mapped[str | None] = mapped_column(String(32))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    # 只为“已验证”身份写入；升级主体与时间必须可追溯（V3.2.7.2）。
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    verified_by: Mapped[str | None] = mapped_column(String(64))


class SaveEvidence(TimestampMixin, Base):
    """一条存档身份证据（只存规范化哈希与公开诊断字段，不存原始内存/文件内容）。"""

    __tablename__ = "save_evidences"
    __table_args__ = (
        Index("ix_save_evidence_identity_observed", "save_identity_id", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    save_identity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    fm_save_id: Mapped[int | None] = mapped_column(Integer, index=True)
    evidence_type: Mapped[str] = mapped_column(String(40), nullable=False)
    evidence_source: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    evidence_version: Mapped[str | None] = mapped_column(String(64))
    confidence: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    session_id: Mapped[int | None] = mapped_column(Integer, index=True)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class SaveSession(TimestampMixin, Base):
    """一次游戏进程内的存档会话。

    ``session_key`` 只用于区分进程会话，绝不作为存档身份；同一进程可先后加载多个存档。
    """

    __tablename__ = "save_sessions"
    __table_args__ = (
        UniqueConstraint("session_key", name="uq_save_sessions_session_key"),
        Index("ix_save_session_identity", "save_identity_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int | None] = mapped_column(Integer, index=True)
    save_identity_id: Mapped[int | None] = mapped_column(Integer, index=True)
    process_id: Mapped[int | None] = mapped_column(Integer)
    process_start_time: Mapped[datetime | None] = mapped_column(DateTime)
    session_key: Mapped[str] = mapped_column(String(128), nullable=False)
    session_started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    session_ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    game_build: Mapped[str | None] = mapped_column(String(64))
    plugin_version: Mapped[str | None] = mapped_column(String(32))
    agent_id: Mapped[str | None] = mapped_column(String(64))
    session_status: Mapped[str] = mapped_column(String(16), default="created", nullable=False)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    invalidated_reason: Mapped[str | None] = mapped_column(String(64))
    # 会话创建时所属存档的写入代次；存档切换后该值落后于 gate.generation，旧会话不得再写。
    session_epoch: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class SaveWriteGate(TimestampMixin, Base):
    """每个存档唯一的写入代次门（V3.2.7.3）。

    ``generation`` 只增不减：存档切换、会话轮换或显式失效都会推进它，使所有绑定旧代次的
    Worker 在最终提交时被数据库条件更新拒绝。``current_session_id`` 是唯一获得写入资格的会话。
    """

    __tablename__ = "save_write_gates"
    __table_args__ = (
        UniqueConstraint("fm_save_id", name="uq_save_write_gate_save"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    generation: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_session_id: Mapped[int | None] = mapped_column(Integer)
    current_identity_id: Mapped[int | None] = mapped_column(Integer)
    last_switch_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_switch_reason: Mapped[str | None] = mapped_column(String(64))


class SaveIdentityConflict(TimestampMixin, Base):
    """一次无法自动裁决的存档身份冲突，保留证据供人工处理。"""

    __tablename__ = "save_identity_conflicts"
    __table_args__ = (Index("ix_save_conflict_status", "status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int | None] = mapped_column(Integer, index=True)
    current_identity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    conflicting_identity_id: Mapped[int | None] = mapped_column(Integer)
    conflict_reason: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)
    conflict_evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="open", nullable=False)
    resolution: Mapped[str | None] = mapped_column(String(16))
    resolved_by: Mapped[str | None] = mapped_column(String(64))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    notes: Mapped[str | None] = mapped_column(Text)


class SaveIdentityAuditEvent(TimestampMixin, Base):
    """存档身份/会话/采集的不可变审计事件（V3.2.7.2 Phase 6）。

    只追加，不覆盖：错误的结论通过新的修正事件表达。``evidence_summary`` 只存规范化摘要，
    不存原始内存或存档内容。
    """

    __tablename__ = "save_identity_audit_events"
    __table_args__ = (
        Index("ix_save_identity_audit_identity", "identity_id", "occurred_at"),
        Index("ix_save_identity_audit_session", "session_id", "occurred_at"),
        Index("ix_save_identity_audit_capture", "capture_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int | None] = mapped_column(Integer, index=True)
    identity_id: Mapped[int | None] = mapped_column(Integer)
    session_id: Mapped[int | None] = mapped_column(Integer)
    capture_id: Mapped[int | None] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    old_status: Mapped[str | None] = mapped_column(String(24))
    new_status: Mapped[str | None] = mapped_column(String(24))
    old_fingerprint: Mapped[str | None] = mapped_column(String(128))
    new_fingerprint: Mapped[str | None] = mapped_column(String(128))
    evidence_summary: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    actor: Mapped[str] = mapped_column(String(64), default="backend", nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(64))


@event.listens_for(SaveIdentityAuditEvent, "before_update")
@event.listens_for(SaveIdentityAuditEvent, "before_delete")
def _reject_save_identity_audit_rewrite(*_args: object) -> None:
    """审计事件不可覆盖：修正必须追加新事件。"""
    raise ValueError("save_identity_audit_events 是不可覆盖的审计表：禁止更新或删除")


# ---------------------------------------------------------------------------
# V3.2.9 全库球员身份治理
#
# 设计原则（与任务书 §1/§3/§5 一致）：
# * UID 只是「存档内关联键」，不是全球永久身份；所有观测都带存档身份作用域。
# * 无法确定的球员保留为候选或冲突，绝不自动合并。
# * 人工审核只产生「人类已确认」这类状态，Verified 仍由 V3.2.8.1 的门控决定，
#   API 不接受客户端直接把状态写成 Verified。
# ---------------------------------------------------------------------------

#: ``player_uid_observations.status`` 的取值。
UID_OBSERVATION_STATUSES = ("Valid", "Missing", "Duplicate", "Conflicted", "Stale", "Unsupported")
#: ``player_identity_links.verification_status`` 的取值。
#: 注意：这里没有 Verified —— Verified 属于 V3.2.8.1 的作用域模型，本层不生产它。
IDENTITY_LINK_STATUSES = (
    "Unverified",
    "Candidate",
    "ConfirmedByHuman",
    "Stale",
    "Conflicted",
    "Rejected",
)
#: 人工审核队列状态。
IDENTITY_REVIEW_STATUSES = (
    "PendingHumanReview",
    "Confirmed",
    "Rejected",
    "KeptIndependent",
    "Deferred",
    "Stale",
)
#: 批处理任务状态。
SCAN_RUN_STATUSES = ("Queued", "Running", "Paused", "Completed", "Failed", "Cancelled")


class PlayerUidObservation(TimestampMixin, Base):
    """一次带作用域的 UID 观测（只追加）。

    ``observation_key`` 是幂等键：同一次扫描重放不会产生第二行。作用域包含存档、存档身份指纹、
    会话、来源、采集时间与实例，任何一项变化都是新的观测，不会覆盖历史。
    ``uid`` 保留原始文本（含前导零），``uid_status`` 是统一分类结果（valid/sentinel/missing/invalid）。
    """

    __tablename__ = "player_uid_observations"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "observation_key", name="uq_uid_observation_save_key"),
        Index("ix_uid_observation_save_uid", "fm_save_id", "uid"),
        Index("ix_uid_observation_save_status", "fm_save_id", "status"),
        Index("ix_uid_observation_instance", "player_instance_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    observation_key: Mapped[str] = mapped_column(String(64), nullable=False)
    save_identity_fingerprint: Mapped[str | None] = mapped_column(String(128))
    session_key: Mapped[str | None] = mapped_column(String(128))
    player_instance_id: Mapped[int | None] = mapped_column(ForeignKey("player_instances.id"))
    player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), index=True)
    uid: Mapped[str | None] = mapped_column(String(64))
    uid_status: Mapped[str] = mapped_column(String(16), nullable=False)
    uid_reason: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    game_build: Mapped[str | None] = mapped_column(String(64))
    layout_version: Mapped[str | None] = mapped_column(String(32))
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    attribute_record_digest: Mapped[str | None] = mapped_column(String(64))
    evidence_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # 重复/冲突时指向「另一条记录所属的球员」，不合并、只留证据。
    conflicting_player_id: Mapped[int | None] = mapped_column(Integer)


class PlayerIdentityLink(TimestampMixin, Base):
    """Canonical 球员与某个存档内实例之间的关联（只追加 + 显式失效）。

    历史不覆盖：关联失效写 ``valid_to`` 并追加新行，``superseded_by_id`` 指向新行。
    ``verification_status`` 永远不含 Verified；Verified 由 V3.2.8.1 的 C# 门控给出。
    """

    __tablename__ = "player_identity_links"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "link_key", name="uq_identity_link_save_key"),
        Index("ix_identity_link_save_player", "fm_save_id", "canonical_player_id"),
        Index("ix_identity_link_save_uid", "fm_save_id", "save_local_uid"),
        Index("ix_identity_link_save_instance", "fm_save_id", "player_instance_id"),
        Index("ix_identity_link_status", "fm_save_id", "verification_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canonical_player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False, index=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int | None] = mapped_column(ForeignKey("player_instances.id"))
    save_local_uid: Mapped[str | None] = mapped_column(String(64))
    uid_occurrence: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source_record_id: Mapped[str | None] = mapped_column(String(64))
    verification_status: Mapped[str] = mapped_column(String(24), default="Candidate", nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    link_key: Mapped[str] = mapped_column(String(64), nullable=False)
    linked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime)
    superseded_by_id: Mapped[int | None] = mapped_column(Integer)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class PlayerIdentityReviewItem(TimestampMixin, Base):
    """人工审核队列的一条待处理身份问题（同名/UID 重复/跨存档/UID 冲突）。

    ``item_key`` 保证重复扫描幂等；同一问题不会因为多跑一次扫描而出现两行。
    已由人工处理的条目不会被后续扫描覆盖（扫描只在不存在时创建）。
    """

    __tablename__ = "player_identity_review_items"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "item_key", name="uq_identity_review_save_key"),
        Index("ix_identity_review_save_status", "fm_save_id", "status"),
        Index("ix_identity_review_save_type", "fm_save_id", "item_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    item_key: Mapped[str] = mapped_column(String(64), nullable=False)
    item_type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="warning", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PendingHumanReview", nullable=False)
    # 乐观锁版本（V3.2.9.2）：每次状态变更 +1；客户端提交决定时必须携带读取到的版本。
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    subject_uid: Mapped[str | None] = mapped_column(String(64))
    primary_player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    candidate_player_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    conflict_reason: Mapped[str | None] = mapped_column(String(64))
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)


class PlayerIdentityReviewAction(Base):
    """审核操作的不可变审计行（追加写，禁止更新/删除）。"""

    __tablename__ = "player_identity_review_actions"
    __table_args__ = (
        Index("ix_identity_review_action_item", "review_id", "created_at"),
        UniqueConstraint("review_id", "request_key", name="uq_identity_review_action_request"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    review_id: Mapped[int] = mapped_column(
        ForeignKey("player_identity_review_items.id"), nullable=False, index=True
    )
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(24))
    new_status: Mapped[str] = mapped_column(String(24), nullable=False)
    # 乐观锁版本快照（V3.2.9.2）：历史必须能追溯"从哪个版本改到哪个版本"。
    previous_version: Mapped[int | None] = mapped_column(Integer)
    new_version: Mapped[int | None] = mapped_column(Integer)
    # 幂等键（V3.2.9.2）：同一 review 上重复提交同一 key 不重复追加历史。
    request_key: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(String(512))
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


@event.listens_for(PlayerIdentityReviewAction, "before_update")
@event.listens_for(PlayerIdentityReviewAction, "before_delete")
def _reject_identity_review_action_rewrite(*_args: object) -> None:
    raise ValueError("player_identity_review_actions 是不可覆盖的审计表：禁止更新或删除")


class IdentityScanRun(TimestampMixin, Base):
    """一次全库身份扫描的批次状态，用于有界批处理、幂等重放与断点恢复。

    ``payload_checksum`` 是作用域描述（存档 + 存档身份指纹 + 构建 + 布局 + 实例范围）的哈希；
    恢复时重算不一致就拒绝继续，避免在错误存档/错误布局上复用旧进度。
    """

    __tablename__ = "identity_scan_runs"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "scan_id", name="uq_identity_scan_save_scan"),
        Index("ix_identity_scan_save_status", "fm_save_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    scan_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="Queued", nullable=False)
    cursor: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    batch_size: Mapped[int] = mapped_column(Integer, default=200, nullable=False)
    total_instances: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    matched_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    conflict_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    payload_checksum: Mapped[str | None] = mapped_column(String(64))
    save_identity_fingerprint: Mapped[str | None] = mapped_column(String(128))
    game_build: Mapped[str | None] = mapped_column(String(64))
    layout_version: Mapped[str | None] = mapped_column(String(32))
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class CrossSaveIdentityCandidate(TimestampMixin, Base):
    """不同存档之间「可能是同一个现实球员」的候选（不自动合并）。

    相同 UID 只是证据之一：``uid_equal`` 记录它，但跨存档 UID 不构成身份。
    """

    __tablename__ = "cross_save_identity_candidates"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id", "other_save_id", "subject_player_id", "other_player_id",
            name="uq_cross_save_pair",
        ),
        Index("ix_cross_save_save_status", "fm_save_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    other_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    subject_player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False, index=True)
    other_player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False, index=True)
    normalized_name: Mapped[str] = mapped_column(String(128), nullable=False)
    birth_date: Mapped[date | None] = mapped_column(Date)
    match_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="CrossSaveCandidate", nullable=False)
    uid_equal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class DataRepairAudit(TimestampMixin, Base):
    """V3.3.0 自动导入引擎的修复与隔离审计（只追加，不覆盖）。

    一行代表「一个实体行上的一条决策」：

    * ``decision='repaired'``：Level 1/2 修复已应用，``before_json`` / ``after_json`` 保留原值与新值；
    * ``decision='quarantined'``：Level 3 隔离，该行没有写入正式数据，``requires_review=True``。

    幂等键是 ``(import_job_id, entity, row_index, rule_id, field)``：同一批次重复执行不会重复写审计。
    原始报文本身仍保存在 ``import_jobs.raw_payload_path``，审计只记录必要的前后值。
    """

    __tablename__ = "data_repair_audits"
    __table_args__ = (
        UniqueConstraint(
            "import_job_id", "entity", "row_index", "rule_id", "field",
            name="uq_data_repair_job_row_rule",
        ),
        Index("ix_data_repair_save_scan", "fm_save_id", "scan_id"),
        Index("ix_data_repair_save_decision", "fm_save_id", "decision"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    # 导入任务；隔离行在任务创建前就被拦下时允许为空，但正式写入的修复必然绑定任务。
    import_job_id: Mapped[int | None] = mapped_column(ForeignKey("import_jobs.id"), index=True)
    scan_id: Mapped[str | None] = mapped_column(String(64))
    entity: Mapped[str] = mapped_column(String(16), nullable=False)
    row_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(16), default="1", nullable=False)
    level: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    field: Mapped[str | None] = mapped_column(String(64))
    before_json: Mapped[str | None] = mapped_column(Text)
    after_json: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(32))
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    result: Mapped[str] = mapped_column(String(16), default="applied", nullable=False)
    requires_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    executed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


@event.listens_for(DataRepairAudit, "before_update")
@event.listens_for(DataRepairAudit, "before_delete")
def _reject_data_repair_audit_rewrite(*_args: object) -> None:
    """修复审计不可覆盖：错误决策通过新增修正记录表达。"""
    raise ValueError("data_repair_audits 是不可覆盖的审计表：禁止更新或删除")


# ---------------------------------------------------------------------------
# V3.3.2-05 AI Transfer Director
#
# 只新增：交易状态历史、报价草稿、谈判与谈判事件。合同/费用/租借分别复用
# player_snapshots / transfer_history + transfer_fee_components / loan_records，
# 不建立重复的 contract_snapshots 或 transfer_financials 表。
# 所有金额列 nullable：NULL 表示来源未提供，界面显示“未知”，绝不以 0 代替。
# ---------------------------------------------------------------------------

class TransferStatusHistory(TimestampMixin, Base):
    """一笔历史转会的状态变化（只追加）。

    重复导入同一状态不新增行；同一笔交易从 agreed 变 completed 时保留旧状态。
    """

    __tablename__ = "transfer_status_history"
    __table_args__ = (
        UniqueConstraint(
            "transfer_id", "new_status", "changed_at",
            name="uq_transfer_status_transfer_new_changed",
        ),
        Index("ix_transfer_status_save_time", "fm_save_id", "changed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transfer_id: Mapped[int] = mapped_column(ForeignKey("transfer_history.id"), nullable=False, index=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    previous_status: Mapped[str | None] = mapped_column(String(16))
    new_status: Mapped[str] = mapped_column(String(16), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    source: Mapped[str | None] = mapped_column(String(32))
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class TransferOffer(TimestampMixin, Base):
    """一套由确定性引擎生成、可保存的报价方案。

    ``source`` 只能是 ``ai_estimate`` 或 ``user_confirmed``：报价不是游戏内事实，
    不得回写成交字段。
    """

    __tablename__ = "transfer_offers"
    __table_args__ = (
        Index("ix_transfer_offers_save_player", "fm_save_id", "player_instance_id"),
        Index("ix_transfer_offers_save_direction", "fm_save_id", "direction"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    offer_type: Mapped[str] = mapped_column(String(16), nullable=False)
    base_fee: Mapped[float | None] = mapped_column(Float)
    immediate_payment: Mapped[float | None] = mapped_column(Float)
    installments_total: Mapped[float | None] = mapped_column(Float)
    addons_potential: Mapped[float | None] = mapped_column(Float)
    total_committed: Mapped[float | None] = mapped_column(Float)
    potential_total: Mapped[float | None] = mapped_column(Float)
    sell_on_pct: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(8), default="EUR", nullable=False)
    wage_impact: Mapped[float | None] = mapped_column(Float)
    # V3.3.2-05-05 租借条款：NULL 表示来源未提供或该方案不适用，绝不以 0 代替。
    loan_fee: Mapped[float | None] = mapped_column(Float)
    wage_contribution_pct: Mapped[float | None] = mapped_column(Float)
    buy_option_fee: Mapped[float | None] = mapped_column(Float)
    buy_obligation_fee: Mapped[float | None] = mapped_column(Float)
    loan_months: Mapped[int | None] = mapped_column(Integer)
    risk_level: Mapped[str] = mapped_column(String(8), default="medium", nullable=False)
    rationale_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(32), default="transfer-offer-1", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="ai_estimate", nullable=False)
    created_by: Mapped[str] = mapped_column(String(16), default="engine", nullable=False)


class TransferNegotiation(TimestampMixin, Base):
    """一次用户真实谈判的记录。只能由用户确认或导入文件产生。"""

    __tablename__ = "transfer_negotiations"
    __table_args__ = (
        Index("ix_negotiation_save_status", "fm_save_id", "status"),
        Index("ix_negotiation_save_player", "fm_save_id", "player_instance_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    offer_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_offers.id"), index=True)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", nullable=False)
    round_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    initial_ask: Mapped[float | None] = mapped_column(Float)
    user_offer: Mapped[float | None] = mapped_column(Float)
    counter_offer: Mapped[float | None] = mapped_column(Float)
    final_fee: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(8), default="EUR", nullable=False)
    final_terms_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    reject_reason: Mapped[str | None] = mapped_column(String(256))
    source: Mapped[str] = mapped_column(String(32), default="user_confirmed", nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class NegotiationEvent(TimestampMixin, Base):
    """谈判过程事件（只追加）。

    幂等键：同一谈判下 ``event_type`` + ``occurred_at`` + ``amount`` + ``event_data_json``
    完全一致时不重复写入。
    """

    __tablename__ = "negotiation_events"
    __table_args__ = (
        Index("ix_negotiation_event_negotiation", "negotiation_id", "occurred_at"),
        Index("ix_negotiation_event_save", "fm_save_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    negotiation_id: Mapped[int] = mapped_column(
        ForeignKey("transfer_negotiations.id"), nullable=False, index=True
    )
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(24), nullable=False)
    amount: Mapped[float | None] = mapped_column(Float)
    event_data_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="user_confirmed", nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class TransferFeedback(TimestampMixin, Base):
    """V3.3.2-07 用户记录的谈判结果反馈。

    只记录用户确认或导入的真实结果；``dedupe_key`` 由存档、球员、方向、结果、金额与备注
    确定性哈希得到，同一反馈重复提交不会重复计入学习统计。只有 ``outcome=completed``
    且金额有效时才会派生成交案例。
    """

    __tablename__ = "transfer_feedback"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_transfer_feedback_dedupe"),
        Index("ix_transfer_feedback_save_instance", "fm_save_id", "player_instance_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[float | None] = mapped_column(Float)
    offer_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_offers.id"))
    negotiation_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_negotiations.id"))
    note: Mapped[str | None] = mapped_column(String(256))
    source: Mapped[str] = mapped_column(String(32), default="user_confirmed", nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)


class TransferOpportunity(TimestampMixin, Base):
    """当前存档的一次转会机会（物化结果，可由重扫重建）。

    ``verified_status`` 区分游戏字段直接读取的 ``confirmed`` 与规则推测的 ``inferred``；
    推断结果不得回写成挂牌/离队意愿。各评分为 NULL 表示该维度数据不足，不是 0 分。
    """

    __tablename__ = "transfer_opportunities"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id", "player_instance_id", "opportunity_type", name="uq_opportunity_save_instance_type"
        ),
        Index("ix_opportunity_save_type_active", "fm_save_id", "opportunity_type", "active"),
        Index("ix_opportunity_save_primary", "fm_save_id", "is_primary", "active"),
        Index("ix_opportunity_save_score", "fm_save_id", "overall_score"),
        Index("ix_opportunity_save_instance", "fm_save_id", "player_instance_id"),
        Index("ix_opportunity_save_scan_token", "fm_save_id", "scan_token"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    opportunity_type: Mapped[str] = mapped_column(String(24), nullable=False)
    verified_status: Mapped[str] = mapped_column(String(12), default="confirmed", nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 每名球员只保留一个主机会（优先级 listed > loan_listed > release_listed > contract_expiring > ai_inferred），
    # 供默认列表无重复分页；按类型筛选时仍可看到全部条目。
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # V3.3.2-05.2：本次扫描的令牌。全量扫描结束后据此安全下线未再出现的旧机会，
    # 扫描被取消时保留旧值，避免半写入造成误下线。
    scan_token: Mapped[str | None] = mapped_column(String(36))
    detail_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    ability_score: Mapped[float | None] = mapped_column(Float)
    squad_fit_score: Mapped[float | None] = mapped_column(Float)
    opportunity_score: Mapped[float | None] = mapped_column(Float)
    financial_score: Mapped[float | None] = mapped_column(Float)
    overall_score: Mapped[float | None] = mapped_column(Float)
    recommendation_group: Mapped[str | None] = mapped_column(String(16))
    score_confidence: Mapped[float | None] = mapped_column(Float)


class TransferOpportunityEvent(TimestampMixin, Base):
    """机会状态变化历史（只追加）。

    只在状态真正变化时写入：首次发现、撤销、重新出现、合同分桶变化、推测信号变化。
    幂等键包含 ``observed_at``，重复扫描同一时刻不会重复写。
    """

    __tablename__ = "transfer_opportunity_events"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id", "player_instance_id", "opportunity_type", "event_type", "observed_at",
            name="uq_opportunity_event_dedup",
        ),
        Index("ix_opportunity_event_save_time", "fm_save_id", "observed_at"),
        Index("ix_opportunity_event_save_instance", "fm_save_id", "player_instance_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    opportunity_type: Mapped[str] = mapped_column(String(24), nullable=False)
    event_type: Mapped[str] = mapped_column(String(24), nullable=False)
    previous_value: Mapped[str | None] = mapped_column(String(64))
    new_value: Mapped[str | None] = mapped_column(String(64))
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class BackgroundTask(TimestampMixin, Base):
    """V3.3.2-05.2 本地后台任务（扫描 / 俱乐部关联修复）。

    状态持久化在数据库里，进程内由有界线程池执行；不使用外部队列。同存档同锁键
    只允许一个活跃任务：由部分唯一索引兜底，不能只靠前端按钮禁用。
    """

    __tablename__ = "background_tasks"
    __table_args__ = (
        UniqueConstraint("task_id", name="uq_background_task_task_id"),
        Index("ix_background_task_save_status", "fm_save_id", "status"),
        Index("ix_background_task_type_status", "task_type", "status"),
        Index(
            "uq_background_task_active_lock",
            "fm_save_id",
            "lock_key",
            unique=True,
            sqlite_where=text("status IN ('PENDING','RUNNING','CANCELLING')"),
            postgresql_where=text("status IN ('PENDING','RUNNING','CANCELLING')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(String(36), nullable=False)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    task_type: Mapped[str] = mapped_column(String(24), nullable=False)
    # 并发粒度：scan（全量/增量/恢复共用）/ club_link（关联修复）。
    lock_key: Mapped[str] = mapped_column(String(16), default="scan", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False)
    progress: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    matched: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(512))
    checkpoint_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    result_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(64))
    source_snapshot_id: Mapped[int | None] = mapped_column(Integer)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime)


# ---------------------------------------------------------------------------
# V3.3.2-08 在线持续学习
#
# 学习会话保存游标与状态；事件日志只追加并按存档内指纹去重；俱乐部画像保存
# 增量统计；学习动态只记录真实事件或真实策略变化。不复制 transfer_history /
# loan_records / player_availability / transfer_negotiations 等既有表。
# ---------------------------------------------------------------------------


class TransferLearningSession(TimestampMixin, Base):
    """单个存档的在线学习会话：状态、游标、检查点与累计计数。"""

    __tablename__ = "transfer_learning_sessions"
    __table_args__ = (
        UniqueConstraint("fm_save_id", name="uq_learning_session_save"),
        Index("ix_learning_session_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), default="STOPPED", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_monitor_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_learning_at: Mapped[datetime | None] = mapped_column(DateTime)
    events_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    events_new: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    events_skipped: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    learning_cycles: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(512))
    last_import_job_id: Mapped[int | None] = mapped_column(Integer)
    cursor_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class TransferLearningEvent(TimestampMixin, Base):
    """在线学习观测到的转会/市场事件（只追加）。

    ``event_key`` 是存档内确定性指纹；唯一约束兜底重复读取、页面重复加载、
    重启与存档切换造成的重复写入。``learning_eligible`` 只有真实成交/租借才为真，
    挂牌变化、推测与用户报价事件不得进入价格统计。
    """

    __tablename__ = "transfer_learning_events"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "event_key", name="uq_learning_event_save_key"),
        Index("ix_learning_event_save_time", "fm_save_id", "observed_at"),
        Index("ix_learning_event_save_type", "fm_save_id", "event_type"),
        Index("ix_learning_event_save_player", "fm_save_id", "player_instance_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    event_key: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    transaction_type: Mapped[str | None] = mapped_column(String(16))
    verification_status: Mapped[str] = mapped_column(String(16), default="CONFIRMED", nullable=False)
    player_instance_id: Mapped[int | None] = mapped_column(ForeignKey("player_instances.id"), index=True)
    player_identity: Mapped[str | None] = mapped_column(String(80))
    buying_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    selling_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    amount: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(8))
    game_date: Mapped[date | None] = mapped_column(Date)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    learning_eligible: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class ClubTransferProfile(TimestampMixin, Base):
    """单个存档内一家俱乐部的转会画像（增量统计）。

    ``priority`` 为 ``global`` 或 ``focus``；与用户俱乐部发生过交易/谈判的俱乐部
    自动升级为 focus。统计按买入/卖出/租借分开，多币种不混算。
    """

    __tablename__ = "club_transfer_profiles"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "club_id", name="uq_club_profile_save_club"),
        Index("ix_club_profile_save_priority", "fm_save_id", "priority"),
        Index("ix_club_profile_save_sample", "fm_save_id", "sample_size"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), nullable=False, index=True)
    priority: Mapped[str] = mapped_column(String(8), default="global", nullable=False)
    last_event_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stats_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    confidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class TransferLearningActivity(TimestampMixin, Base):
    """用户可读的学习动态；只由真实事件或真实策略变化产生。"""

    __tablename__ = "transfer_learning_activities"
    __table_args__ = (
        Index("ix_learning_activity_save_time", "fm_save_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    activity_type: Mapped[str] = mapped_column(String(24), nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    detail_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_learning_events.id"))
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"))


class SquadDiagnostic(TimestampMixin, Base):
    """V4.3 Phase 4：阵容诊断快照。

    每次导入/日期推进等触发只写入一条快照；``inputs_json`` 记录本次参与计算的信号指纹，
    ``payload_json`` 是完整诊断，``changes_json`` 是与上一条快照的差异（首次为 ``None``）。
    同一存档同一指纹重复触发不会写新行，避免「每次全量重算」。
    """

    __tablename__ = "squad_diagnostics"
    __table_args__ = (
        Index("ix_squad_diagnostics_save_time", "fm_save_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    trigger: Mapped[str] = mapped_column(String(32), nullable=False)
    season: Mapped[str | None] = mapped_column(String(16))
    game_date: Mapped[date | None] = mapped_column(Date)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(32), nullable=False)
    inputs_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    changes_json: Mapped[str | None] = mapped_column(Text)


class ManagerCareerSpell(TimestampMixin, Base):
    """V4.3 Phase 5：经理任期（一次「执教某俱乐部」的连续区间）。

    同一存档可出现多段：A→B→A 是三个区间，旧区间只关闭、绝不被新俱乐部覆盖。
    ``manager_name`` 为空表示 Reader 没有提供经理身份，``manager_status='unknown'``：
    依赖经理身份的归因结论必须标记 BLOCKED，绝不按俱乐部名称或存档名推断姓名。
    """

    __tablename__ = "manager_career_spells"
    __table_args__ = (
        Index("ix_manager_spells_save_time", "fm_save_id", "start_observed_at"),
        Index("ix_manager_spells_save_current", "fm_save_id", "is_current"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    # 故意不加外键：与 fm_saves.user_club_id 相同，历史区间允许俱乐部行缺失时保留原始标识。
    club_id: Mapped[int | None] = mapped_column(Integer)
    club_uid: Mapped[str | None] = mapped_column(String(64))
    club_name: Mapped[str | None] = mapped_column(String(128))
    manager_name: Mapped[str | None] = mapped_column(String(128))
    manager_status: Mapped[str] = mapped_column(String(16), default="unknown", nullable=False)
    season: Mapped[str | None] = mapped_column(String(16))
    start_game_date: Mapped[date | None] = mapped_column(Date)
    end_game_date: Mapped[date | None] = mapped_column(Date)
    start_observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    end_observed_at: Mapped[datetime | None] = mapped_column(DateTime)
    source: Mapped[str] = mapped_column(String(24), default="import", nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class DecisionRecord(TimestampMixin, Base):
    """V4.3 Phase 6：AI 建议 → 用户采纳 → 真实结果 的追踪记录。

    一条记录只描述一次建议及其后续真实结果；同一任务/主体/动作由 ``dedupe_key`` 保证幂等。
    ``outcome`` 只写用户确认的真实结果，缺失保持 NULL；成交金额未知时绝不补 0。
    结论可回溯到当时的经理区间（``career_spell_id``），旧俱乐部任期内的建议不能被当作当前建议采纳。
    """

    __tablename__ = "decision_records"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_decision_records_dedupe"),
        Index("ix_decision_records_save_created", "fm_save_id", "created_at"),
        Index("ix_decision_records_save_status", "fm_save_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    task_id: Mapped[str | None] = mapped_column(String(36), index=True)
    conversation_id: Mapped[int | None] = mapped_column(Integer)
    career_spell_id: Mapped[int | None] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(32), default="general", nullable=False)
    subject_type: Mapped[str] = mapped_column(String(16), default="general", nullable=False)
    subject_id: Mapped[int | None] = mapped_column(Integer)
    subject_name: Mapped[str | None] = mapped_column(String(128))
    direction: Mapped[str | None] = mapped_column(String(8))
    action: Mapped[str | None] = mapped_column(String(32))
    confidence: Mapped[str | None] = mapped_column(String(16))
    recommendation_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="proposed", nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(16))
    outcome_amount: Mapped[float | None] = mapped_column(Float)
    feedback_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_feedback.id"))
    note: Mapped[str | None] = mapped_column(String(256))
    adopted_at: Mapped[datetime | None] = mapped_column(DateTime)
    outcome_at: Mapped[datetime | None] = mapped_column(DateTime)
    source: Mapped[str] = mapped_column(String(24), default="agent", nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)


class DataRepairRecord(TimestampMixin, Base):
    """V4.3.2 Phase 6：自动/半自动数据修复审计。

    只记录可确定、可回滚的格式类修复（如首尾空白、空字符串归一）。身份冲突、金额未知、
    俱乐部不确定等无法确定真值的问题不允许自动修复，因此不会出现在本表中。
    """

    __tablename__ = "data_repair_records"
    __table_args__ = (Index("ix_data_repairs_save_created", "fm_save_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    target_table: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[int] = mapped_column(Integer, nullable=False)
    field: Mapped[str] = mapped_column(String(64), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    rule_code: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="applied", nullable=False)
    actor: Mapped[str | None] = mapped_column(String(64))
    reverted_at: Mapped[datetime | None] = mapped_column(DateTime)





# ---------------------------------------------------------------------------
# V4.4.0 全球转会市场学习
#
# 只新增学习/覆盖/条款/预算/推荐/方案/评估所需的表；历史交易仍写 transfer_history，
# 学习事件仍写 transfer_learning_events，决策反馈仍写 decision_records，避免重复建模。
# 所有表都带 fm_save_id，事实数据严格按存档隔离；未知金额保持 NULL。
# ---------------------------------------------------------------------------


class TransferWindow(TimestampMixin, Base):
    """一个存档内某个赛季的转会窗口。

    ``start_date`` / ``end_date`` 只在能从可信游戏日期推导时写入，否则为 NULL 并把
    ``coverage_status`` 标为 UNKNOWN。不同国家窗口不一致时保留原始交易日期，
    不强行归并到同一区间。
    """

    __tablename__ = "transfer_windows"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "season_id", "window_type", name="uq_transfer_window_save_season_type"),
        Index("ix_transfer_window_save_status", "fm_save_id", "scan_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    season_id: Mapped[str] = mapped_column(String(16), nullable=False)
    window_type: Mapped[str] = mapped_column(String(8), nullable=False)  # SUMMER / WINTER / UNKNOWN
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(32), default="derived", nullable=False)
    coverage_status: Mapped[str] = mapped_column(String(16), default="NOT_SCANNED", nullable=False)
    scan_status: Mapped[str] = mapped_column(String(16), default="NOT_STARTED", nullable=False)
    last_scanned_at: Mapped[datetime | None] = mapped_column(DateTime)
    anchor_game_date: Mapped[date | None] = mapped_column(Date)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class GlobalMarketCoverage(TimestampMixin, Base):
    """全球市场覆盖：按窗口/国家/联赛/俱乐部记录发现、采集、验证、失败数量。

    覆盖不能只根据已读到的俱乐部反推；未确认的国家/联赛保持 PARTIAL/UNKNOWN。
    """

    __tablename__ = "global_market_coverage"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "scope_key", name="uq_coverage_save_scope"),
        Index("ix_coverage_save_window_status", "fm_save_id", "transfer_window_id", "coverage_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    scope_key: Mapped[str] = mapped_column(String(160), nullable=False)
    country_id: Mapped[str | None] = mapped_column(String(64))
    league_id: Mapped[str | None] = mapped_column(String(64))
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    season_id: Mapped[str] = mapped_column(String(16), nullable=False)
    transfer_window_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_windows.id"), index=True)
    discovered_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    captured_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    verified_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    coverage_status: Mapped[str] = mapped_column(String(16), default="NOT_SCANNED", nullable=False)
    source: Mapped[str | None] = mapped_column(String(32))
    last_scanned_at: Mapped[datetime | None] = mapped_column(DateTime)
    detail_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class TransferClause(TimestampMixin, Base):
    """结构化交易条款（分期、奖金、二转分成、租借、买断等）。

    与 ``TransferFeeComponent`` 并存：后者是历史导入的轻量费用组成，本表承载更完整的
    条款语义。未知金额/比例保持 NULL，不生成默认值；``verification_status`` 区分
    VERIFIED / IMPORTED / INFERRED / UNKNOWN / REVIEW_REQUIRED。
    """

    __tablename__ = "transfer_clauses"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "dedupe_key", name="uq_transfer_clause_dedupe"),
        Index("ix_transfer_clause_save_transfer", "fm_save_id", "transfer_id"),
        Index("ix_transfer_clause_save_type", "fm_save_id", "clause_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_history.id"), index=True)
    clause_type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(8))
    percentage: Mapped[float | None] = mapped_column(Float)
    trigger_condition: Mapped[str | None] = mapped_column(String(256))
    payment_due_date: Mapped[date | None] = mapped_column(Date)
    payment_schedule: Mapped[str | None] = mapped_column(Text)
    mandatory: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    conditional: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    verification_status: Mapped[str] = mapped_column(String(16), default="UNKNOWN", nullable=False)
    raw_value: Mapped[str | None] = mapped_column(Text)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)


class TransferClauseOutcome(TimestampMixin, Base):
    """条款触发与支付结果（V4.5.3-R1）。

    存档是否保存触发/支付结果必须逐项验证；未读取到的字段保持 NULL，
    不使用“已触发概率”或 AI 预测填充。``trigger_status`` / ``payment_status``
    的取值见 ``transfer_ledger.constants``，未知一律 ``UNKNOWN``。
    """

    __tablename__ = "transfer_clause_outcomes"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "dedupe_key", name="uq_clause_outcome_save_dedupe"),
        Index("ix_clause_outcome_save_clause", "fm_save_id", "clause_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    clause_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_clauses.id"), index=True)
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_history.id"), index=True)
    trigger_status: Mapped[str] = mapped_column(String(24), default="UNKNOWN", nullable=False)
    payment_status: Mapped[str] = mapped_column(String(24), default="UNKNOWN", nullable=False)
    triggered_at: Mapped[date | None] = mapped_column(Date)
    paid_amount: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(8))
    source_record_id: Mapped[str | None] = mapped_column(String(64))
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)


class TransferPaymentInstallment(TimestampMixin, Base):
    """分期付款的每一期（V4.5.3-R1）。

    原始存档只提供“金额 / 期数 / 间隔月数”，且“金额是总额还是每期”尚未验证，
    因此逐期 ``amount`` 与 ``due_date`` 保持 NULL，
    ``schedule_basis='UNVERIFIED_SEMANTICS'`` 明确这不是原始逐期字段。
    """

    __tablename__ = "transfer_payment_installments"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "dedupe_key", name="uq_installment_save_dedupe"),
        Index("ix_installment_save_transfer", "fm_save_id", "transfer_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_history.id"), index=True)
    clause_id: Mapped[int | None] = mapped_column(ForeignKey("transfer_clauses.id"), index=True)
    installment_index: Mapped[int] = mapped_column(Integer, nullable=False)
    installment_count: Mapped[int | None] = mapped_column(Integer)
    interval_months: Mapped[int | None] = mapped_column(Integer)
    amount: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(8))
    due_date: Mapped[date | None] = mapped_column(Date)
    paid_amount: Mapped[float | None] = mapped_column(Float)
    paid_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(24), default="UNKNOWN", nullable=False)
    schedule_basis: Mapped[str] = mapped_column(String(24), default="STORED", nullable=False)
    source_record_id: Mapped[str | None] = mapped_column(String(64))
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)


class TransferLedgerRun(TimestampMixin, Base):
    """一次账本提取/审计运行（V4.5.3-R1）。

    只记录真实统计：发现行数、语义可判定行数、已验证交易、条款读取状态与覆盖率。
    没有条款记录 ≠ 没有条款，计数在 ``coverage_json`` 中分状态保存。
    """

    __tablename__ = "transfer_ledger_runs"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "run_key", name="uq_ledger_run_save_key"),
        Index("ix_ledger_run_save_time", "fm_save_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    run_key: Mapped[str] = mapped_column(String(64), nullable=False)
    save_scope_key: Mapped[str | None] = mapped_column(String(64))
    game_build: Mapped[str | None] = mapped_column(String(64))
    game_date: Mapped[date | None] = mapped_column(Date)
    section_schema: Mapped[int | None] = mapped_column(Integer)
    rows_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_parsed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_completed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_pending: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_other: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    transactions_verified: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    transactions_partial: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    transactions_unverified: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    clauses_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    installments_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    coverage_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="COMPLETED", nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class RecruitmentBudgetSnapshot(TimestampMixin, Base):
    """一次引援预算快照。

    ``total_budget`` 只有用户输入或真实读取时才非空；``is_user_input`` 区分来源。
    未提供预算时保持 NULL，推荐必须降级为 UNKNOWN 而不是假设 0。
    """

    __tablename__ = "recruitment_budget_snapshots"
    __table_args__ = (
        Index("ix_budget_snapshot_save_time", "fm_save_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(8), default="EUR", nullable=False)
    total_budget: Mapped[float | None] = mapped_column(Float)
    committed_immediate: Mapped[float | None] = mapped_column(Float)
    available_total: Mapped[float | None] = mapped_column(Float)
    wage_budget: Mapped[float | None] = mapped_column(Float)
    game_date: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(24), default="user_input", nullable=False)
    is_user_input: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), default="user_provided", nullable=False)
    detail_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class RecruitmentRecommendation(TimestampMixin, Base):
    """有限预算引援推荐结果（可重算物化）。

    ``confidence`` 区分 VERIFIED/DERIVED/ESTIMATED/INFERRED/UNKNOWN；
    预计费用来自历史成交统计时必须标注 ``basis``，不能当作报价。
    """

    __tablename__ = "recruitment_recommendations"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "dedupe_key", name="uq_recruitment_rec_save_dedupe"),
        Index("ix_recruitment_rec_save_score", "fm_save_id", "score"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    target_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"))
    position_group: Mapped[str | None] = mapped_column(String(16))
    age: Mapped[int | None] = mapped_column(Integer)
    ca: Mapped[int | None] = mapped_column(Integer)
    pa: Mapped[int | None] = mapped_column(Integer)
    estimated_fixed_fee: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(8))
    wage_estimate: Mapped[float | None] = mapped_column(Float)
    transaction_difficulty: Mapped[str] = mapped_column(String(16), default="UNKNOWN", nullable=False)
    recommended_structure: Mapped[str] = mapped_column(String(24), default="PERMANENT", nullable=False)
    budget_pressure: Mapped[str] = mapped_column(String(16), default="UNKNOWN", nullable=False)
    score: Mapped[float | None] = mapped_column(Float)
    confidence: Mapped[str] = mapped_column(String(16), default="UNKNOWN", nullable=False)
    basis: Mapped[str] = mapped_column(String(32), default="market_knowledge", nullable=False)
    reasons_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    risks_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(32), default="v4.4.3", nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)


class TransferProposal(TimestampMixin, Base):
    """AI 生成的交易结构方案（比较用，不自动执行）。

    ``upfront_fee`` / ``future_certain_amount`` / ``conditional_amount`` /
    ``potential_amount`` 分开存储，禁止简单相加当成确定成交价。
    """

    __tablename__ = "transfer_proposals"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "dedupe_key", name="uq_transfer_proposal_save_dedupe"),
        Index("ix_transfer_proposal_save_player", "fm_save_id", "player_instance_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    player_instance_id: Mapped[int] = mapped_column(ForeignKey("player_instances.id"), nullable=False, index=True)
    target_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"))
    structure_type: Mapped[str] = mapped_column(String(24), nullable=False)
    upfront_fee: Mapped[float | None] = mapped_column(Float)
    fixed_fee: Mapped[float | None] = mapped_column(Float)
    installments_total: Mapped[float | None] = mapped_column(Float)
    future_certain_amount: Mapped[float | None] = mapped_column(Float)
    conditional_amount: Mapped[float | None] = mapped_column(Float)
    potential_amount: Mapped[float | None] = mapped_column(Float)
    wage_cost: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(8))
    budget_pressure: Mapped[str] = mapped_column(String(16), default="UNKNOWN", nullable=False)
    evidence_support: Mapped[str] = mapped_column(String(16), default="NONE", nullable=False)
    negotiation_difficulty: Mapped[str] = mapped_column(String(16), default="UNKNOWN", nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), default="INFERRED", nullable=False)
    risks_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    basis_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)


class LearningEvaluation(TimestampMixin, Base):
    """学习效果评估（价格误差、条款偏好准确率、覆盖率）。

    没有足够样本时 ``status='INSUFFICIENT_SAMPLE'``，绝不输出无统计意义的百分比。
    """

    __tablename__ = "learning_evaluations"
    __table_args__ = (
        Index("ix_learning_evaluation_save_time", "fm_save_id", "created_at"),
        Index("ix_learning_evaluation_save_type", "fm_save_id", "evaluation_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    evaluation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(32), default="v4.4.2", nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="INSUFFICIENT_SAMPLE", nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    metrics_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    window_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    notes: Mapped[str | None] = mapped_column(String(512))

class SaveSnapshot(TimestampMixin, Base):
    """一次通过一致性校验的存档磁盘快照（V4.5.0）。

    只记录快照的元数据与哈希；原始副本保存在受控目录（默认 ``backend/data`` 下），
    永不入库、永不覆盖源存档。``consistency_status`` 不是 ``verified`` 的结果不写入。
    """

    __tablename__ = "save_snapshots"
    __table_args__ = (Index("ix_save_snapshot_save_taken", "fm_save_id", "taken_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int | None] = mapped_column(ForeignKey("fm_saves.id"), index=True)
    source_path_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_file_name: Mapped[str | None] = mapped_column(String(256))
    source_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    source_modified_at: Mapped[datetime | None] = mapped_column(DateTime)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    consistency_status: Mapped[str] = mapped_column(String(16), default="verified", nullable=False)
    reason: Mapped[str | None] = mapped_column(String(32))
    game_build: Mapped[str | None] = mapped_column(String(64))
    game_date: Mapped[date | None] = mapped_column(Date)
    manifest_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    taken_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class ContractEvent(TimestampMixin, Base):
    """由合同链或独立证据派生的球员事件（V4.5.0）。

    与 ``transfer_history`` 严格分离：合同链派生的 ``CLUB_CHANGED`` 等事件
    不代表转会完成；``fee_amount`` 在本路线中恒为 NULL，绝不用工资或猜测值填充。
    """

    __tablename__ = "contract_events"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "dedupe_key", name="uq_contract_event_save_dedupe"),
        Index("ix_contract_event_save_player", "fm_save_id", "player_uid"),
        Index("ix_contract_event_save_type", "fm_save_id", "event_type"),
        Index("ix_contract_event_save_date", "fm_save_id", "event_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False)
    save_snapshot_id: Mapped[int | None] = mapped_column(
        ForeignKey("save_snapshots.id"), index=True
    )
    player_uid: Mapped[str | None] = mapped_column(String(64))
    player_name: Mapped[str | None] = mapped_column(String(128))
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    event_category: Mapped[str] = mapped_column(String(16), nullable=False)
    from_club_uid: Mapped[str | None] = mapped_column(String(64))
    from_club_name: Mapped[str | None] = mapped_column(String(128))
    to_club_uid: Mapped[str | None] = mapped_column(String(64))
    to_club_name: Mapped[str | None] = mapped_column(String(128))
    # 事件发生时间：合同链不能证明转会成交日期，因此这里保持 NULL。
    event_date: Mapped[date | None] = mapped_column(Date)
    contract_start: Mapped[date | None] = mapped_column(Date)
    contract_end: Mapped[date | None] = mapped_column(Date)
    contract_kind: Mapped[str | None] = mapped_column(String(64))
    wage: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(8))
    clauses_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    # 合同链不提供转会费；未知金额必须为 NULL。
    fee_amount: Mapped[float | None] = mapped_column(Float)
    fee_currency: Mapped[str | None] = mapped_column(String(8))
    evidence_source: Mapped[str] = mapped_column(String(48), nullable=False)
    derivation_rule: Mapped[str | None] = mapped_column(String(256))
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False)
    chain_index: Mapped[int | None] = mapped_column(Integer)
    raw_record_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    reasons_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)


class SaveBindingRecord(TimestampMixin, Base):
    """存档身份绑定结果（V4.5.1）。

    只追加匹配结论：``logical_key`` 是 A→B→A 隔离的依据，``file_key`` 只代表文件版本，
    两者混用会把“同一存档保存后”误判成另一个存档。
    """

    __tablename__ = "save_binding_records"
    __table_args__ = (
        Index("ix_save_binding_save_observed", "fm_save_id", "observed_at"),
        Index("ix_save_binding_logical_key", "logical_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int | None] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    logical_key: Mapped[str | None] = mapped_column(String(64), index=True)
    file_key: Mapped[str | None] = mapped_column(String(64))
    runtime_key: Mapped[str | None] = mapped_column(String(64))
    career_key: Mapped[str | None] = mapped_column(String(64))
    source_path_hash: Mapped[str | None] = mapped_column(String(64))
    source_file_name: Mapped[str | None] = mapped_column(String(256))
    file_sha256: Mapped[str | None] = mapped_column(String(64))
    game_build: Mapped[str | None] = mapped_column(String(64))
    game_date: Mapped[str | None] = mapped_column(String(32))
    manager_name: Mapped[str | None] = mapped_column(String(128))
    club_name: Mapped[str | None] = mapped_column(String(128))
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    reasons_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class TransferEvidenceRecord(TimestampMixin, Base):
    """一条独立转会证据（V4.5.1）。不同来源只追加，永不相互覆盖。"""

    __tablename__ = "transfer_evidence_records"
    __table_args__ = (
        Index("ix_transfer_evidence_save_player", "fm_save_id", "player_uid"),
        Index("ix_transfer_evidence_group", "fm_save_id", "transfer_group_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False)
    transfer_group_key: Mapped[str | None] = mapped_column(String(160), index=True)
    source: Mapped[str] = mapped_column(String(48), nullable=False)
    player_uid: Mapped[str | None] = mapped_column(String(64))
    player_name: Mapped[str | None] = mapped_column(String(128))
    from_club_uid: Mapped[str | None] = mapped_column(String(64))
    from_club_name: Mapped[str | None] = mapped_column(String(128))
    to_club_uid: Mapped[str | None] = mapped_column(String(64))
    to_club_name: Mapped[str | None] = mapped_column(String(128))
    event_date: Mapped[date | None] = mapped_column(Date)
    fee_amount: Mapped[float | None] = mapped_column(Float)
    fee_currency: Mapped[str | None] = mapped_column(String(8))
    transfer_kind: Mapped[str | None] = mapped_column(String(32))
    reference: Mapped[str | None] = mapped_column(String(256))
    observed_at: Mapped[datetime | None] = mapped_column(DateTime)
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class ReconstructedTransferEvent(TimestampMixin, Base):
    """由独立证据还原的历史转会事件（V4.5.1）。

    与 ``contract_events`` 分开：合同事件不得升格为转会；``fee_amount`` 未知为 NULL。
    """

    __tablename__ = "reconstructed_transfer_events"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "dedupe_key", name="uq_reconstructed_transfer_save_dedupe"),
        Index("ix_reconstructed_transfer_save_date", "fm_save_id", "event_date"),
        Index("ix_reconstructed_transfer_save_type", "fm_save_id", "event_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False)
    transfer_group_key: Mapped[str] = mapped_column(String(160), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    player_uid: Mapped[str | None] = mapped_column(String(64))
    player_name: Mapped[str | None] = mapped_column(String(128))
    from_club_uid: Mapped[str | None] = mapped_column(String(64))
    from_club_name: Mapped[str | None] = mapped_column(String(128))
    to_club_uid: Mapped[str | None] = mapped_column(String(64))
    to_club_name: Mapped[str | None] = mapped_column(String(128))
    event_date: Mapped[date | None] = mapped_column(Date)
    fee_amount: Mapped[float | None] = mapped_column(Float)
    fee_currency: Mapped[str | None] = mapped_column(String(8))
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), default="low", nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    reasons_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    contract_event_keys_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)


class GameTransferCaptureSession(TimestampMixin, Base):
    """一次游戏内转会历史采集会话（V4.5.2）。

    采集会话只对应一个存档与一个作用域（俱乐部/联赛/国家）。全球扫描由多个会话组成，
    覆盖率的分母来自实际发现的可访问项，而不是预设值。
    """

    __tablename__ = "game_transfer_capture_sessions"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "session_key", name="uq_game_transfer_session_key"),
        Index("ix_game_transfer_session_save_status", "fm_save_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    session_key: Mapped[str] = mapped_column(String(96), nullable=False)
    scope: Mapped[str] = mapped_column(String(16), default="club", nullable=False)
    scope_ref: Mapped[str | None] = mapped_column(String(128))
    season: Mapped[str | None] = mapped_column(String(16))
    window: Mapped[str | None] = mapped_column(String(16))
    game_date: Mapped[date | None] = mapped_column(Date)
    game_build: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="open", nullable=False)
    parser_version: Mapped[str] = mapped_column(String(48), nullable=False)
    pages_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pages_captured: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pages_failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_verified: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_partial: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_low: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_rejected: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    coverage_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    notes_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class GameTransferCapturePage(TimestampMixin, Base):
    """采集到的单个游戏页面及其原始证据。"""

    __tablename__ = "game_transfer_capture_pages"
    __table_args__ = (
        UniqueConstraint("session_id", "page_key", name="uq_game_transfer_page_key"),
        Index("ix_game_transfer_page_session", "session_id", "page_index"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("game_transfer_capture_sessions.id"), nullable=False, index=True
    )
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    page_key: Mapped[str] = mapped_column(String(160), nullable=False)
    page_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    season: Mapped[str | None] = mapped_column(String(16))
    window: Mapped[str | None] = mapped_column(String(16))
    scope: Mapped[str] = mapped_column(String(16), default="club", nullable=False)
    scope_ref: Mapped[str | None] = mapped_column(String(128))
    page_title: Mapped[str | None] = mapped_column(String(256))
    page_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    page_type: Mapped[str | None] = mapped_column(String(32))
    detection_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    screenshot_path: Mapped[str | None] = mapped_column(String(512))
    screenshot_sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    ocr_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ocr_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    rows_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="captured", nullable=False)
    parser_version: Mapped[str] = mapped_column(String(48), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    notes_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)


class GameTransferCaptureRow(TimestampMixin, Base):
    """页面中的单条转会候选（保留 OCR 原文与置信度）。"""

    __tablename__ = "game_transfer_capture_rows"
    __table_args__ = (
        UniqueConstraint("page_id", "row_index", name="uq_game_transfer_row_page_index"),
        Index("ix_game_transfer_row_session", "session_id"),
        Index("ix_game_transfer_row_save_date", "fm_save_id", "transfer_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("game_transfer_capture_sessions.id"), nullable=False, index=True
    )
    page_id: Mapped[int] = mapped_column(
        ForeignKey("game_transfer_capture_pages.id"), nullable=False, index=True
    )
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    row_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    player_name: Mapped[str | None] = mapped_column(String(128))
    player_uid: Mapped[str | None] = mapped_column(String(64), index=True)
    from_club_name: Mapped[str | None] = mapped_column(String(128))
    from_club_uid: Mapped[str | None] = mapped_column(String(64))
    to_club_name: Mapped[str | None] = mapped_column(String(128))
    to_club_uid: Mapped[str | None] = mapped_column(String(64))
    transfer_date: Mapped[date | None] = mapped_column(Date)
    fee_raw: Mapped[str | None] = mapped_column(String(128))
    fee_amount: Mapped[float | None] = mapped_column(Float)
    fee_currency: Mapped[str | None] = mapped_column(String(8))
    potential_fee_raw: Mapped[str | None] = mapped_column(String(128))
    potential_fee_amount: Mapped[float | None] = mapped_column(Float)
    transfer_type: Mapped[str] = mapped_column(String(24), default="unknown", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="unknown", nullable=False)
    direction: Mapped[str | None] = mapped_column(String(8))
    confidence: Mapped[str] = mapped_column(String(16), default="LOW", nullable=False)
    verification_status: Mapped[str] = mapped_column(String(24), default="LOW", nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    raw_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    reasons_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)


class GameTransferCaptureCheckpoint(TimestampMixin, Base):
    """采集断点：每个枚举项（俱乐部/联赛/赛季/窗口/页）一条，幂等重试。"""

    __tablename__ = "game_transfer_capture_checkpoints"
    __table_args__ = (
        UniqueConstraint("session_id", "item_key", name="uq_game_transfer_checkpoint_item"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("game_transfer_capture_sessions.id"), nullable=False, index=True
    )
    item_key: Mapped[str] = mapped_column(String(200), nullable=False)
    scope: Mapped[str] = mapped_column(String(16), default="page", nullable=False)
    target: Mapped[str | None] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(512))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# V4.5.3 被动式后台同步 / 全球交易事件
# ---------------------------------------------------------------------------


class PassiveSyncState(TimestampMixin, Base):
    """一个存档作用域（``save_scope_key``）的后台同步状态与断点（V4.5.3）。

    ``save_scope_key`` 来自 :class:`app.services.save_identity_binding.SaveIdentity.logical_key`，
    因此 A→B→A 存档切换会回到各自独立的检查点，不会共用游标。

    ``checkpoint_json`` 只保存**可复核**的增量信息（文件键、快照哈希、游戏日期、
    合同链指纹、已处理事件数），不保存内存地址或游戏内部指针。
    """

    __tablename__ = "passive_sync_states"
    __table_args__ = (
        UniqueConstraint("save_scope_key", name="uq_passive_sync_scope"),
        Index("ix_passive_sync_save_updated", "fm_save_id", "updated_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int | None] = mapped_column(Integer, index=True)
    save_scope_key: Mapped[str] = mapped_column(String(64), nullable=False)
    file_key: Mapped[str | None] = mapped_column(String(64))
    game_build: Mapped[str | None] = mapped_column(String(64))
    game_date: Mapped[date | None] = mapped_column(Date)
    identity_status: Mapped[str] = mapped_column(String(24), default="UNKNOWN", nullable=False)
    phase: Mapped[str] = mapped_column(String(24), default="IDLE", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_tick_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(String(512))
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    checkpoint_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    metrics_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    notes_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)


class DataSourceHealth(TimestampMixin, Base):
    """数据源健康度（每个存档 + 数据源一条），由后台同步写入。"""

    __tablename__ = "data_source_health"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "source_type", name="uq_data_source_health_save_source"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="UNKNOWN", nullable=False)
    capability_status: Mapped[str] = mapped_column(String(24), default="UNVERIFIED", nullable=False)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(String(512))
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class GlobalTransferEvent(TimestampMixin, Base):
    """全球交易事件（V4.5.3）。

    与 V4.5.1 的 ``reconstructed_transfer_events``、V4.5.2 的 ``game_transfer_capture_rows``
    分开存储：本表是“事件 + 状态机 + 多来源证据”的聚合视图，原始证据保留在
    :class:`GlobalTransferEvidence`，状态变化保留在 :class:`GlobalTransferEventTransition`。

    所有不可取得的字段必须为 ``NULL``：不得补造金额、日期或条款。
    """

    __tablename__ = "global_transfer_events"
    __table_args__ = (
        UniqueConstraint("fm_save_id", "dedupe_key", name="uq_global_transfer_save_dedupe"),
        Index("ix_global_transfer_save_status", "fm_save_id", "transaction_status"),
        Index("ix_global_transfer_save_date", "fm_save_id", "transfer_date"),
        Index("ix_global_transfer_save_player", "fm_save_id", "player_uid"),
        Index("ix_global_transfer_save_scope", "save_scope_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    transfer_event_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)
    save_scope_key: Mapped[str] = mapped_column(String(64), nullable=False)
    player_uid: Mapped[str | None] = mapped_column(String(64))
    player_name_original: Mapped[str | None] = mapped_column(String(128))
    player_name_chinese: Mapped[str | None] = mapped_column(String(128))
    source_club_uid: Mapped[str | None] = mapped_column(String(64))
    source_club_name: Mapped[str | None] = mapped_column(String(128))
    destination_club_uid: Mapped[str | None] = mapped_column(String(64))
    destination_club_name: Mapped[str | None] = mapped_column(String(128))
    transfer_type: Mapped[str | None] = mapped_column(String(24))
    transaction_status: Mapped[str] = mapped_column(String(24), default="UNKNOWN", nullable=False)
    transfer_date: Mapped[date | None] = mapped_column(Date)
    announcement_date: Mapped[date | None] = mapped_column(Date)
    effective_date: Mapped[date | None] = mapped_column(Date)
    transfer_fee_original: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(8))
    normalized_fee: Mapped[float | None] = mapped_column(Float)
    loan_fee: Mapped[float | None] = mapped_column(Float)
    wage_contribution: Mapped[float | None] = mapped_column(Float)
    add_ons: Mapped[float | None] = mapped_column(Float)
    sell_on_clause: Mapped[float | None] = mapped_column(Float)
    contract_length: Mapped[int | None] = mapped_column(Integer)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), default="low", nullable=False)
    verification_status: Mapped[str] = mapped_column(String(24), default="UNVERIFIED", nullable=False)
    evidence_class: Mapped[str] = mapped_column(String(24), default="OBSERVED_FACT", nullable=False)
    evidence_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_bilateral: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    conflict_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class GlobalTransferEventTransition(TimestampMixin, Base):
    """交易状态变化（只追加，永不覆盖旧状态）。

    幂等键 ``(event_id, to_status, evidence_key)``：同一证据重复扫描不会重复记一次转换。
    """

    __tablename__ = "global_transfer_event_transitions"
    __table_args__ = (
        UniqueConstraint(
            "event_id", "to_status", "evidence_key", name="uq_global_transition_event_status_evidence"
        ),
        Index("ix_global_transition_event_time", "event_id", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("global_transfer_events.id"), nullable=False, index=True
    )
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    from_status: Mapped[str | None] = mapped_column(String(24))
    to_status: Mapped[str] = mapped_column(String(24), nullable=False)
    evidence_key: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_class: Mapped[str] = mapped_column(String(24), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(256))
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class GlobalTransferEvidence(TimestampMixin, Base):
    """交易事件的一条独立证据（只追加，不覆盖）。

    ``payload_sha256`` 让同一证据在重复扫描时可以被识别并跳过。
    """

    __tablename__ = "global_transfer_evidence"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id", "event_id", "evidence_key", name="uq_global_evidence_event_key"
        ),
        Index("ix_global_evidence_save_source", "fm_save_id", "source_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    event_id: Mapped[int | None] = mapped_column(
        ForeignKey("global_transfer_events.id"), index=True
    )
    evidence_key: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_class: Mapped[str] = mapped_column(String(24), nullable=False)
    source_ref: Mapped[str | None] = mapped_column(String(256))
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# V4.5.4：全球统一货币系统与双向学习
#
# 三条边界必须一直分开：
# 1. 原始金额（游戏数据）永不改写，保留币种与来源；
# 2. 用户显示币种只是界面偏好，不写回游戏金额；
# 3. AI 归一化金额使用带日期、来源与可信度的汇率快照，并可追溯到原始金额。
#
# 汇率一律按十进制字符串保存，避免浮点累计误差；未知币种/无汇率时保持 NULL。
# ---------------------------------------------------------------------------


class CurrencyRateSnapshot(TimestampMixin, Base):
    """某一日期生效的一组汇率（基准币种 → 各币种）。

    ``rates_json`` 的值是十进制字符串（例如 ``{"USD": "1.0835"}``），
    读取端必须用 :class:`decimal.Decimal` 解析。同一基准币种 + 生效日期 + 来源唯一，
    重复刷新不会产生重复行；历史换算只能使用 ``effective_date <= 交易日期`` 的快照。
    """

    __tablename__ = "currency_rate_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "base_currency", "effective_date", "source", name="uq_currency_rate_base_date_source"
        ),
        Index("ix_currency_rate_base_date", "base_currency", "effective_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    base_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    rates_json: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    rate_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)


class CurrencyDisplayPreference(TimestampMixin, Base):
    """用户的全局显示币种偏好；只影响展示，不改变任何原始金额。"""

    __tablename__ = "currency_display_preferences"
    __table_args__ = (UniqueConstraint("user_id", name="uq_currency_pref_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    display_currency: Mapped[str] = mapped_column(String(8), default="EUR", nullable=False)
    #: default / user / save_detection；用户显式选择后自动同步不得覆盖。
    source: Mapped[str] = mapped_column(String(24), default="default", nullable=False)
    #: V4.5.7 货币模式：follow_fm27（默认，跟随游戏）/ independent（用户独立显示）。
    mode: Mapped[str] = mapped_column(
        String(24), default="follow_fm27", server_default="follow_fm27", nullable=False
    )
    show_original: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    show_rate_source: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class SaveCurrencyProfile(TimestampMixin, Base):
    """单个存档的货币识别结果与证据。

    ``status`` 取 CONFIRMED / DETECTED / CONFLICT / UNKNOWN；
    无法识别时 ``currency`` 为 NULL，跨币种比较必须跳过该存档，
    绝不默认 EUR 或 USD。
    """

    __tablename__ = "save_currency_profiles"
    __table_args__ = (UniqueConstraint("fm_save_id", name="uq_save_currency_profile_save"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    currency: Mapped[str | None] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), default="UNKNOWN", nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(32), default="detection", nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class CurrencyIndexCalibration(TimestampMixin, Base):
    """FM27 偏好文件“货币索引 → ISO 4217”的真实校准记录（全局、非按存档）。

    只有 ``verification=VERIFIED_MAPPING`` 且 ``game_build`` 与存档构建一致的记录
    才允许自动应用；构建未知或未校准时保持 UNKNOWN，绝不猜测。
    """

    __tablename__ = "currency_index_calibrations"
    __table_args__ = (
        UniqueConstraint(
            "game_build", "currency_index", name="uq_currency_calibration_build_index"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    game_build: Mapped[str | None] = mapped_column(String(64), index=True)
    currency_index: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    iso_code: Mapped[str] = mapped_column(String(8), nullable=False)
    label: Mapped[str | None] = mapped_column(String(64))
    symbol: Mapped[str | None] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    method: Mapped[str] = mapped_column(Text, default="", nullable=False)
    verification: Mapped[str] = mapped_column(
        String(24), default="UNVERIFIED_MAPPING", nullable=False
    )
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class CurrencyConversion(TimestampMixin, Base):
    """一次金额归一化的可追溯记录（AI 标准化币种）。

    作用域用 ``scope_type`` + ``scope_id`` 表达（transfer / clause / learning_event 等），
    原始金额与原始币种永不丢失；``converted_amount`` 只有在汇率可用时才非空。
    """

    __tablename__ = "currency_conversions"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id",
            "scope_type",
            "scope_id",
            "target_currency",
            name="uq_currency_conversion_scope",
        ),
        Index("ix_currency_conversion_save_scope", "fm_save_id", "scope_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    scope_type: Mapped[str] = mapped_column(String(24), nullable=False)
    scope_id: Mapped[int] = mapped_column(Integer, nullable=False)
    original_amount: Mapped[float | None] = mapped_column(Numeric(24, 4))
    original_currency: Mapped[str | None] = mapped_column(String(8))
    target_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    converted_amount: Mapped[float | None] = mapped_column(Numeric(24, 4))
    rate: Mapped[float | None] = mapped_column(Numeric(24, 10))
    rate_date: Mapped[date | None] = mapped_column(Date)
    rate_source: Mapped[str | None] = mapped_column(String(64))
    rate_snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("currency_rate_snapshots.id"))
    status: Mapped[str] = mapped_column(String(24), default="UNKNOWN", nullable=False)
    trust: Mapped[str] = mapped_column(String(24), default="UNVERIFIED", nullable=False)
    converted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class ClubTransferRelationship(TimestampMixin, Base):
    """买方 ↔ 卖方俱乐部的长期交易关系（同一存档内，增量学习）。

    汇率不可用时保留每个币种的计数，不把不同币种金额相加。
    """

    __tablename__ = "club_transfer_relationships"
    __table_args__ = (
        UniqueConstraint(
            "fm_save_id", "buyer_club_id", "seller_club_id", name="uq_club_relationship_pair"
        ),
        Index("ix_club_relationship_save_buyer", "fm_save_id", "buyer_club_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fm_save_id: Mapped[int] = mapped_column(ForeignKey("fm_saves.id"), nullable=False, index=True)
    buyer_club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), nullable=False, index=True)
    seller_club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), nullable=False, index=True)
    last_event_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stats_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    confidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
