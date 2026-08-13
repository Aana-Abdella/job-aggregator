from __future__ import annotations

import dataclasses
import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_aggregator.domain.intelligence import SKILLS
from job_aggregator.domain.models import (
    DuplicateResult,
    ProcessedJob,
    RawJob,
    TelegramMessage,
    WorkplaceType,
)
from job_aggregator.domain.normalization import canonicalize_url, stable_hash
from job_aggregator.domain.policies import ExistingIdentity
from job_aggregator.infrastructure.db.models import (
    CategoryRecord,
    CollectionRunRecord,
    CompanyRecord,
    DuplicateMatchRecord,
    JobIdentityKeyRecord,
    JobRecord,
    JobSkillRecord,
    ProcessingLogRecord,
    RawJobRecord,
    SkillAliasRecord,
    SkillRecord,
    SourceRecord,
    TelegramChannelRecord,
    TelegramPostRecord,
)

CATEGORIES = (
    ("frontend-development", "Frontend Development"),
    ("backend-development", "Backend Development"),
    ("full-stack-development", "Full Stack Development"),
    ("mobile-development", "Mobile Development"),
    ("devops", "DevOps"),
    ("cloud", "Cloud"),
    ("cybersecurity", "Cybersecurity"),
    ("data-science", "Data Science"),
    ("machine-learning", "Machine Learning"),
    ("ai", "AI"),
    ("blockchain", "Blockchain"),
    ("web3", "Web3"),
    ("ui-ux", "UI/UX"),
    ("qa-testing", "QA/Testing"),
    ("product-management", "Product Management"),
    ("technical-support", "Technical Support"),
    ("internship", "Internship"),
    ("freelance", "Freelance"),
    ("other", "Other"),
)


class IdentityConflict(RuntimeError):
    pass


class CollectionThrottled(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class OutboxItem:
    id: str
    job_id: str
    chat_id: str
    text: str
    apply_url: str
    attempt_count: int


class SqlAlchemyPipelineRepository:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        *,
        channel_id: int | str | None,
        source_min_interval_seconds: int = 900,
    ) -> None:
        self._sessions = sessions
        self._channel_id = str(channel_id) if channel_id is not None else "dry-run"
        self._source_min_interval_seconds = source_min_interval_seconds

    async def bootstrap(self) -> None:
        async with self._sessions.begin() as session:
            for slug, name in CATEGORIES:
                if not await session.scalar(
                    select(CategoryRecord).where(CategoryRecord.slug == slug)
                ):
                    session.add(CategoryRecord(slug=slug, name=name))
            for definition in SKILLS:
                slug = re.sub(r"[^a-z0-9]+", "-", definition.canonical.casefold()).strip("-")
                skill = await session.scalar(select(SkillRecord).where(SkillRecord.slug == slug))
                if skill is None:
                    skill = SkillRecord(name=definition.canonical, slug=slug)
                    session.add(skill)
                    await session.flush()
                for alias in definition.aliases:
                    normalized_alias = alias.casefold().strip()
                    if not await session.scalar(
                        select(SkillAliasRecord).where(
                            SkillAliasRecord.normalized_alias == normalized_alias
                        )
                    ):
                        session.add(
                            SkillAliasRecord(
                                skill_id=skill.id,
                                normalized_alias=normalized_alias,
                            )
                        )
            if not await session.scalar(select(SourceRecord).where(SourceRecord.key == "remotive")):
                session.add(
                    SourceRecord(
                        key="remotive",
                        name="Remotive",
                        base_url="https://remotive.com",
                        rate_limit_config={
                            "minimum_interval_seconds": self._source_min_interval_seconds
                        },
                    )
                )
            if not await session.scalar(
                select(TelegramChannelRecord).where(TelegramChannelRecord.key == "default")
            ):
                session.add(TelegramChannelRecord(key="default", chat_id=self._channel_id))

    async def begin_collection(self, source_key: str) -> str:
        async with self._sessions.begin() as session:
            source = await session.scalar(
                select(SourceRecord).where(SourceRecord.key == source_key)
            )
            if source is None:
                raise LookupError(f"unknown source: {source_key}")
            interval = int(source.rate_limit_config.get("minimum_interval_seconds", 0))
            if source.last_success_at and datetime.now(UTC) - source.last_success_at < timedelta(
                seconds=interval
            ):
                raise CollectionThrottled(f"{source_key} collection interval has not elapsed")
            run = CollectionRunRecord(source_id=source.id, cursor_before=source.cursor_state)
            session.add(run)
            await session.flush()
            return str(run.id)

    async def save_raw(self, run_id: str, raw: RawJob) -> tuple[str, bool]:
        payload = json.loads(json.dumps(dataclasses.asdict(raw), default=str))
        payload_hash = stable_hash(payload)
        async with self._sessions.begin() as session:
            run = await session.get(CollectionRunRecord, uuid.UUID(run_id))
            if run is None:
                raise LookupError("collection run not found")
            existing = await session.scalar(
                select(RawJobRecord).where(
                    RawJobRecord.source_id == run.source_id,
                    RawJobRecord.external_id == raw.external_id,
                    RawJobRecord.payload_hash == payload_hash,
                )
            )
            if existing:
                return str(existing.id), False
            record = RawJobRecord(
                source_id=run.source_id,
                collection_run_id=run.id,
                external_id=raw.external_id,
                source_url=raw.source_url,
                canonical_url=canonicalize_url(raw.source_url),
                payload=payload,
                payload_hash=payload_hash,
                source_posted_at=raw.posted_at,
                discovered_at=raw.discovered_at,
            )
            session.add(record)
            await session.flush()
            return str(record.id), True

    async def find_duplicate(self, job: ProcessedJob) -> ExistingIdentity | None:
        async with self._sessions() as session:
            query = (
                select(JobRecord, SourceRecord.key, CompanyRecord.normalized_name)
                .join(SourceRecord, SourceRecord.id == JobRecord.source_id)
                .join(CompanyRecord, CompanyRecord.id == JobRecord.company_id)
                .where(
                    or_(
                        JobRecord.canonical_url == job.canonical_url,
                        JobRecord.content_hash == job.content_hash,
                        (SourceRecord.key == job.source)
                        & (JobRecord.external_id == job.external_id),
                        (CompanyRecord.normalized_name == job.normalized_company)
                        & (JobRecord.normalized_title == job.normalized_title)
                        & (JobRecord.normalized_location == job.normalized_location),
                    )
                )
                .limit(1)
            )
            row = (await session.execute(query)).first()
            if not row:
                return None
            record, source_key, company_name = row
            return ExistingIdentity(
                str(record.id),
                source_key,
                record.external_id,
                record.canonical_url,
                record.content_hash,
                company_name,
                record.normalized_title,
                record.normalized_location,
            )

    async def record_duplicate(self, raw_id: str, result: DuplicateResult) -> None:
        if not result.matched_job_id:
            return
        async with self._sessions.begin() as session:
            session.add(
                DuplicateMatchRecord(
                    raw_job_id=uuid.UUID(raw_id),
                    matched_job_id=uuid.UUID(result.matched_job_id),
                    decision=result.decision.value,
                    score=result.score,
                    signals={"signals": list(result.signals)},
                )
            )
            raw = await session.get(RawJobRecord, uuid.UUID(raw_id))
            if raw:
                raw.processing_status = (
                    "duplicate" if result.decision.value == "exact" else "probable_duplicate"
                )

    async def mark_raw_status(
        self, raw_id: str, status: str, error_code: str | None = None
    ) -> None:
        async with self._sessions.begin() as session:
            raw = await session.get(RawJobRecord, uuid.UUID(raw_id))
            if raw:
                raw.processing_status = status
                raw.last_error_code = error_code[:80] if error_code else None

    async def save_job_and_outbox(
        self,
        raw_id: str,
        job: ProcessedJob,
        message: TelegramMessage | None,
        rejection_reasons: list[str],
    ) -> tuple[str, str]:
        async with self._sessions.begin() as session:
            source = await session.scalar(
                select(SourceRecord).where(SourceRecord.key == job.source)
            )
            category = await session.scalar(
                select(CategoryRecord).where(CategoryRecord.slug == job.category_slug)
            )
            company = await session.scalar(
                select(CompanyRecord)
                .where(CompanyRecord.normalized_name == job.normalized_company)
                .limit(1)
            )
            if not source or not category:
                raise LookupError("source or category catalog missing")
            if not company:
                company = CompanyRecord(name=job.company, normalized_name=job.normalized_company)
                session.add(company)
                await session.flush()
            status = "rejected" if rejection_reasons else "ready_to_publish"
            record = JobRecord(
                external_id=job.external_id,
                source_id=source.id,
                raw_job_id=uuid.UUID(raw_id),
                source_url=job.source_url,
                canonical_url=job.canonical_url,
                title=job.title,
                normalized_title=job.normalized_title,
                company_id=company.id,
                location=job.location,
                normalized_location=job.normalized_location,
                remote=True
                if job.workplace_type == WorkplaceType.REMOTE
                else False
                if job.workplace_type in {WorkplaceType.HYBRID, WorkplaceType.ONSITE}
                else None,
                workplace_type=job.workplace_type.value,
                remote_restriction=job.remote_restriction,
                employment_type=job.employment_type.value,
                salary_min=job.salary.minimum,
                salary_max=job.salary.maximum,
                salary_currency=job.salary.currency,
                salary_period=job.salary.period,
                salary_text=job.salary.original,
                experience_level=job.experience_level.value,
                description=job.description,
                purpose=job.purpose,
                responsibilities=job.responsibilities,
                requirements=job.requirements,
                category_id=category.id,
                posted_at=job.posted_at,
                deadline=job.deadline,
                discovered_at=job.discovered_at,
                status=status,
                content_hash=job.content_hash,
                quality_score=job.quality_score,
            )
            session.add(record)
            await session.flush()
            for match in job.skills:
                slug = re.sub(r"[^a-z0-9]+", "-", match.canonical_name.casefold()).strip("-")
                skill = await session.scalar(select(SkillRecord).where(SkillRecord.slug == slug))
                if skill:
                    session.add(
                        JobSkillRecord(
                            job_id=record.id,
                            skill_id=skill.id,
                            kind=match.kind.value,
                            confidence=match.confidence,
                            evidence=match.evidence,
                        )
                    )
            session.add_all(
                [
                    JobIdentityKeyRecord(
                        job_id=record.id,
                        kind="canonical_job_url",
                        key_hash=stable_hash(job.canonical_url),
                    ),
                    JobIdentityKeyRecord(
                        job_id=record.id, kind="normalized_content", key_hash=job.content_hash
                    ),
                ]
            )
            raw = await session.get(RawJobRecord, uuid.UUID(raw_id))
            if raw:
                raw.processing_status = status
            if message and not rejection_reasons:
                channel = await session.scalar(
                    select(TelegramChannelRecord).where(TelegramChannelRecord.key == "default")
                )
                if not channel:
                    raise LookupError("default Telegram channel missing")
                post = TelegramPostRecord(
                    job_id=record.id,
                    channel_id=channel.id,
                    rendered_content=message.text,
                    apply_url=message.apply_url,
                    content_hash=stable_hash(message.text),
                )
                session.add(post)
            try:
                await session.flush()
            except IntegrityError as exc:
                raise IdentityConflict("job identity already claimed") from exc
            return str(record.id), status

    async def log_event(
        self,
        event: str,
        *,
        source: str,
        entity_id: str | None,
        duration_ms: int | None = None,
        metadata: dict[str, object] | None = None,
        error: str | None = None,
    ) -> None:
        async with self._sessions.begin() as session:
            session.add(
                ProcessingLogRecord(
                    event=event,
                    source=source,
                    entity_id=entity_id,
                    outcome="failure" if error else "success",
                    duration_ms=duration_ms,
                    metadata_json=metadata or {},
                    error_summary=(error or "")[:1000] or None,
                )
            )

    async def finish_collection(
        self,
        run_id: str,
        *,
        discovered: int,
        stored: int,
        duplicates: int,
        failed: int,
        error: str | None = None,
    ) -> None:
        async with self._sessions.begin() as session:
            run = await session.get(CollectionRunRecord, uuid.UUID(run_id))
            if not run:
                return
            run.status = "failed" if error else "completed"
            run.finished_at = datetime.now(UTC)
            run.discovered_count, run.stored_count = discovered, stored
            run.duplicate_count, run.failed_count = duplicates, failed
            run.error_summary = (error or "")[:1000] or None
            source = await session.get(SourceRecord, run.source_id)
            if source:
                if error:
                    source.last_failure_at = datetime.now(UTC)
                    source.consecutive_failures += 1
                else:
                    source.last_success_at = datetime.now(UTC)
                    source.consecutive_failures = 0

    async def claim_outbox(self, worker_id: str, *, limit: int = 10) -> list[OutboxItem]:
        now = datetime.now(UTC)
        async with self._sessions.begin() as session:
            query = (
                select(TelegramPostRecord, TelegramChannelRecord.chat_id)
                .join(
                    TelegramChannelRecord, TelegramChannelRecord.id == TelegramPostRecord.channel_id
                )
                .where(
                    TelegramChannelRecord.enabled.is_(True),
                    TelegramPostRecord.publish_after <= now,
                    or_(
                        (TelegramPostRecord.status.in_(("pending", "retry")))
                        & or_(
                            TelegramPostRecord.next_attempt_at.is_(None),
                            TelegramPostRecord.next_attempt_at <= now,
                        ),
                        (TelegramPostRecord.status == "claimed")
                        & (TelegramPostRecord.claimed_until < now),
                    ),
                )
                .order_by(TelegramPostRecord.created_at)
                .limit(limit)
                .with_for_update(skip_locked=True, of=TelegramPostRecord)
            )
            rows = (await session.execute(query)).all()
            result = []
            for post, chat_id in rows:
                post.status = "claimed"
                post.claimed_by = worker_id
                post.claimed_until = now + timedelta(minutes=5)
                post.attempt_count += 1
                result.append(
                    OutboxItem(
                        str(post.id),
                        str(post.job_id),
                        chat_id,
                        post.rendered_content,
                        post.apply_url,
                        post.attempt_count,
                    )
                )
            return result

    async def mark_outbox_sent(self, item_id: str, chat_id: int, message_id: int) -> None:
        async with self._sessions.begin() as session:
            post = await session.get(TelegramPostRecord, uuid.UUID(item_id))
            if not post:
                return
            post.status, post.sent_at = "sent", datetime.now(UTC)
            post.telegram_chat_id, post.telegram_message_id = chat_id, message_id
            post.claimed_by = None
            post.claimed_until = None
            job = await session.get(JobRecord, post.job_id)
            if job:
                job.status, job.published_at = "published", datetime.now(UTC)
                job.telegram_message_id = message_id

    async def mark_outbox_failed(
        self, item_id: str, error_code: str, *, ambiguous: bool, max_attempts: int = 5
    ) -> None:
        async with self._sessions.begin() as session:
            post = await session.get(TelegramPostRecord, uuid.UUID(item_id))
            if not post:
                return
            post.last_error_code = error_code[:80]
            post.claimed_by = None
            post.claimed_until = None
            if ambiguous:
                post.status = "delivery_unknown"
            elif post.attempt_count >= max_attempts:
                post.status = "failed"
            else:
                post.status = "retry"
                post.next_attempt_at = datetime.now(UTC) + timedelta(
                    seconds=min(30 * 2**post.attempt_count, 3600)
                )
            job = await session.get(JobRecord, post.job_id)
            if job:
                job.status = post.status
