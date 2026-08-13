from __future__ import annotations

import uuid
from datetime import date, datetime
from datetime import time as clock_time
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy import (
    Time as SQLTime,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), onupdate=datetime.now
    )


class SourceRecord(Base, TimestampMixin):
    __tablename__ = "sources"

    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    base_url: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(30), default="api")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    trust_level: Mapped[str] = mapped_column(String(30), default="trusted")
    rate_limit_config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    cursor_state: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)


class CollectionRunRecord(Base):
    __tablename__ = "collection_runs"

    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(30), default="running")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cursor_before: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    cursor_after: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    discovered_count: Mapped[int] = mapped_column(Integer, default=0)
    stored_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text)


class RawJobRecord(Base, TimestampMixin):
    __tablename__ = "raw_jobs"

    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    collection_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("collection_runs.id", ondelete="CASCADE")
    )
    external_id: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    canonical_url: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    payload_hash: Mapped[str] = mapped_column(String(64))
    source_posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    processing_status: Mapped[str] = mapped_column(String(30), default="staged")
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(80))

    __table_args__ = (
        Index(
            "uq_raw_source_external_payload",
            "source_id",
            "external_id",
            "payload_hash",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
        Index("ix_raw_processing", "processing_status", "next_attempt_at"),
        Index("ix_raw_source_discovered", "source_id", text("discovered_at DESC")),
    )


class CompanyRecord(Base, TimestampMixin):
    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(300))
    normalized_name: Mapped[str] = mapped_column(String(300), index=True)
    website_url: Mapped[str | None] = mapped_column(Text)
    logo_url: Mapped[str | None] = mapped_column(Text)


class CategoryRecord(Base, TimestampMixin):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(160), unique=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class SkillRecord(Base, TimestampMixin):
    __tablename__ = "skills"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(160))
    slug: Mapped[str] = mapped_column(String(160), unique=True)
    skill_group: Mapped[str | None] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class SkillAliasRecord(Base):
    __tablename__ = "skill_aliases"

    id: Mapped[uuid.UUID] = uuid_pk()
    skill_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("skills.id", ondelete="CASCADE"))
    normalized_alias: Mapped[str] = mapped_column(String(160), unique=True)
    source_scope: Mapped[str | None] = mapped_column(String(80))


class JobRecord(Base, TimestampMixin):
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = uuid_pk()
    external_id: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id"))
    raw_job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("raw_jobs.id"), unique=True)
    source_url: Mapped[str] = mapped_column(Text)
    canonical_url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(300))
    normalized_title: Mapped[str] = mapped_column(String(300))
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    company_url: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(300))
    normalized_location: Mapped[str | None] = mapped_column(String(300))
    remote: Mapped[bool | None] = mapped_column(Boolean)
    workplace_type: Mapped[str] = mapped_column(String(20), default="unknown")
    remote_restriction: Mapped[str | None] = mapped_column(String(300))
    employment_type: Mapped[str] = mapped_column(String(30), default="unknown")
    salary_min: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    salary_max: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    salary_currency: Mapped[str | None] = mapped_column(String(3))
    salary_period: Mapped[str | None] = mapped_column(String(20))
    salary_text: Mapped[str | None] = mapped_column(Text)
    experience_level: Mapped[str] = mapped_column(String(30), default="unknown")
    description: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str | None] = mapped_column(Text)
    responsibilities: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    requirements: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline: Mapped[date | None] = mapped_column(Date)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(30))
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    quality_score: Mapped[int] = mapped_column(SmallInteger)
    dedup_version: Mapped[int] = mapped_column(SmallInteger, default=1)
    row_version: Mapped[int] = mapped_column(Integer, default=1)

    __table_args__ = (
        CheckConstraint("salary_min IS NULL OR salary_min >= 0", name="ck_salary_min"),
        CheckConstraint("salary_max IS NULL OR salary_max >= salary_min", name="ck_salary_range"),
        CheckConstraint("quality_score BETWEEN 0 AND 100", name="ck_quality_score"),
        Index(
            "uq_jobs_source_external",
            "source_id",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
        Index(
            "ix_jobs_status_recent", "status", text("posted_at DESC"), text("discovered_at DESC")
        ),
        Index(
            "ix_jobs_probable_duplicate", "company_id", "normalized_title", "normalized_location"
        ),
    )


class JobSkillRecord(Base):
    __tablename__ = "job_skills"

    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("skills.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), primary_key=True)
    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    extraction_method: Mapped[str] = mapped_column(String(20), default="rule")
    evidence: Mapped[str] = mapped_column(Text)


class JobIdentityKeyRecord(Base):
    __tablename__ = "job_identity_keys"

    id: Mapped[uuid.UUID] = uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))
    key_hash: Mapped[str] = mapped_column(String(64))
    algorithm_version: Mapped[int] = mapped_column(SmallInteger, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    __table_args__ = (UniqueConstraint("kind", "key_hash", "algorithm_version"),)


class DuplicateMatchRecord(Base):
    __tablename__ = "duplicate_matches"

    id: Mapped[uuid.UUID] = uuid_pk()
    raw_job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("raw_jobs.id", ondelete="CASCADE"))
    matched_job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id"))
    decision: Mapped[str] = mapped_column(String(20))
    score: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    signals: Mapped[dict[str, Any]] = mapped_column(JSONB)
    algorithm_version: Mapped[int] = mapped_column(SmallInteger, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class TelegramChannelRecord(Base, TimestampMixin):
    __tablename__ = "telegram_channels"

    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(String(80), unique=True)
    chat_id: Mapped[str] = mapped_column(String(100), unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    format_config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class TelegramPostRecord(Base, TimestampMixin):
    __tablename__ = "telegram_posts"

    id: Mapped[uuid.UUID] = uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("telegram_channels.id"))
    format_version: Mapped[int] = mapped_column(SmallInteger, default=1)
    rendered_content: Mapped[str] = mapped_column(Text)
    apply_url: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    publish_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger)
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_by: Mapped[str | None] = mapped_column(String(120))
    claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("job_id", "channel_id", "format_version"),
        Index("ix_telegram_outbox", "status", "publish_after", "next_attempt_at", "created_at"),
    )


class ProcessingLogRecord(Base):
    __tablename__ = "processing_logs"

    id: Mapped[uuid.UUID] = uuid_pk()
    event: Mapped[str] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str | None] = mapped_column(String(100))
    outcome: Mapped[str] = mapped_column(String(30), default="success")
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)
    error_summary: Mapped[str | None] = mapped_column(Text)
    correlation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), index=True
    )


class AIExtractionRecord(Base):
    __tablename__ = "ai_extractions"

    id: Mapped[uuid.UUID] = uuid_pk()
    raw_job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("raw_jobs.id", ondelete="CASCADE"))
    input_hash: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(80))
    model: Mapped[str | None] = mapped_column(String(160))
    schema_version: Mapped[int] = mapped_column(SmallInteger)
    prompt_version: Mapped[int] = mapped_column(SmallInteger)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
    validation_status: Mapped[str] = mapped_column(String(30))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    __table_args__ = (
        UniqueConstraint("input_hash", "provider", "model", "schema_version", "prompt_version"),
    )


class AdminAuditRecord(Base):
    __tablename__ = "admin_audit_logs"

    id: Mapped[uuid.UUID] = uuid_pk()
    actor: Mapped[str] = mapped_column(String(160))
    action: Mapped[str] = mapped_column(String(100))
    target_type: Mapped[str] = mapped_column(String(80))
    target_id: Mapped[str] = mapped_column(String(160))
    reason: Mapped[str | None] = mapped_column(String(500))
    correlation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), index=True
    )


class TelegramUserRecord(Base, TimestampMixin):
    __tablename__ = "telegram_users"

    id: Mapped[uuid.UUID] = uuid_pk()
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    username: Mapped[str | None] = mapped_column(String(64))
    language_code: Mapped[str] = mapped_column(String(10), default="en")
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    role_title: Mapped[str | None] = mapped_column(String(160))
    experience_level: Mapped[str] = mapped_column(String(30), default="unknown")
    remote_only: Mapped[bool] = mapped_column(Boolean, default=False)
    preferred_locations: Mapped[list[str]] = mapped_column(ARRAY(String(160)), default=list)
    employment_types: Mapped[list[str]] = mapped_column(ARRAY(String(30)), default=list)
    salary_min: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    salary_currency: Mapped[str | None] = mapped_column(String(3))
    notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    quiet_hours_start: Mapped[clock_time | None] = mapped_column(SQLTime(timezone=False))
    quiet_hours_end: Mapped[clock_time | None] = mapped_column(SQLTime(timezone=False))
    last_active_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class UserCategoryRecord(Base):
    __tablename__ = "user_categories"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("telegram_users.id", ondelete="CASCADE"), primary_key=True
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True
    )


class UserSkillRecord(Base):
    __tablename__ = "user_skills"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("telegram_users.id", ondelete="CASCADE"), primary_key=True
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skills.id", ondelete="CASCADE"), primary_key=True
    )


class SavedJobRecord(Base):
    __tablename__ = "saved_jobs"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("telegram_users.id", ondelete="CASCADE"), primary_key=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    saved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    __table_args__ = (Index("ix_saved_jobs_user_recent", "user_id", text("saved_at DESC")),)


class JobAlertRecord(Base, TimestampMixin):
    __tablename__ = "job_alerts"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("telegram_users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    filters: Mapped[dict[str, Any]] = mapped_column(JSONB)
    frequency: Mapped[str] = mapped_column(String(20), default="immediate")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    minimum_match_score: Mapped[int] = mapped_column(SmallInteger, default=60)
    last_dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint(
            "minimum_match_score BETWEEN 0 AND 100", name="ck_alert_minimum_match_score"
        ),
        Index("ix_job_alerts_delivery", "enabled", "frequency", "last_dispatched_at"),
    )


class NotificationDeliveryRecord(Base, TimestampMixin):
    __tablename__ = "notification_deliveries"

    id: Mapped[uuid.UUID] = uuid_pk()
    alert_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job_alerts.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    telegram_user_id: Mapped[int] = mapped_column(BigInteger)
    match_score: Mapped[int] = mapped_column(SmallInteger)
    match_explanation: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    deliver_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_by: Mapped[str | None] = mapped_column(String(120))
    claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        UniqueConstraint("alert_id", "job_id"),
        CheckConstraint("match_score BETWEEN 0 AND 100", name="ck_delivery_match_score"),
        Index(
            "ix_notification_outbox",
            "status",
            "deliver_after",
            "next_attempt_at",
            "created_at",
        ),
    )
