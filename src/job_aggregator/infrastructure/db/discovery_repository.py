from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

from sqlalchemy import and_, case, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.sql.elements import ColumnElement

from job_aggregator.application.discovery import (
    AlertDelivery,
    JobAlert,
    JobSearchQuery,
    JobView,
    SearchPage,
    UserProfile,
)
from job_aggregator.infrastructure.db.models import (
    CategoryRecord,
    CollectionRunRecord,
    CompanyRecord,
    DuplicateMatchRecord,
    JobAlertRecord,
    JobRecord,
    JobSkillRecord,
    NotificationDeliveryRecord,
    SavedJobRecord,
    SkillRecord,
    SourceRecord,
    TelegramPostRecord,
    TelegramUserRecord,
    UserCategoryRecord,
    UserSkillRecord,
)

VISIBLE_JOB_STATUSES = ("published", "ready_to_publish")


def _query_payload(query: JobSearchQuery) -> dict[str, Any]:
    payload = dataclasses.asdict(query)
    payload.pop("offset", None)
    payload.pop("limit", None)
    return payload


def _query_from_payload(payload: dict[str, Any]) -> JobSearchQuery:
    return JobSearchQuery(
        text=payload.get("text") if isinstance(payload.get("text"), str) else None,
        categories=_string_tuple(payload.get("categories")),
        skills=_string_tuple(payload.get("skills")),
        experience_levels=_string_tuple(payload.get("experience_levels")),
        locations=_string_tuple(payload.get("locations")),
        workplace_types=_string_tuple(payload.get("workplace_types")),
        employment_types=_string_tuple(payload.get("employment_types")),
        entry_level_only=payload.get("entry_level_only") is True,
        offset=_bounded_int(payload.get("offset"), default=0, minimum=0, maximum=10_000),
        limit=_bounded_int(payload.get("limit"), default=5, minimum=1, maximum=20),
    )


def _string_tuple(value: Any) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(item for item in value if isinstance(item, str))


def _bounded_int(value: Any, *, default: int, minimum: int, maximum: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        return default
    return max(minimum, min(value, maximum))


class SqlAlchemyJobDiscoveryRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def upsert_user(
        self, telegram_user_id: int, username: str | None, language_code: str
    ) -> UserProfile:
        async with self._sessions.begin() as session:
            statement = (
                insert(TelegramUserRecord)
                .values(
                    telegram_user_id=telegram_user_id,
                    username=username,
                    language_code=language_code[:10],
                    last_active_at=datetime.now(UTC),
                )
                .on_conflict_do_update(
                    index_elements=[TelegramUserRecord.telegram_user_id],
                    set_={
                        "username": username,
                        "language_code": language_code[:10],
                        "last_active_at": datetime.now(UTC),
                    },
                )
                .returning(TelegramUserRecord.id)
            )
            await session.execute(statement)
        profile = await self.get_profile(telegram_user_id)
        if profile is None:
            raise RuntimeError("failed to create Telegram user")
        return profile

    async def _user(
        self, session: AsyncSession, telegram_user_id: int
    ) -> TelegramUserRecord | None:
        result = await session.scalars(
            select(TelegramUserRecord).where(
                TelegramUserRecord.telegram_user_id == telegram_user_id
            )
        )
        return result.one_or_none()

    async def get_profile(self, telegram_user_id: int) -> UserProfile | None:
        async with self._sessions() as session:
            user = await self._user(session, telegram_user_id)
            if user is None:
                return None
            skills = tuple(
                (
                    await session.scalars(
                        select(SkillRecord.name)
                        .join(UserSkillRecord, UserSkillRecord.skill_id == SkillRecord.id)
                        .where(UserSkillRecord.user_id == user.id)
                        .order_by(SkillRecord.name)
                    )
                ).all()
            )
            categories = tuple(
                (
                    await session.scalars(
                        select(CategoryRecord.slug)
                        .join(
                            UserCategoryRecord,
                            UserCategoryRecord.category_id == CategoryRecord.id,
                        )
                        .where(UserCategoryRecord.user_id == user.id)
                        .order_by(CategoryRecord.name)
                    )
                ).all()
            )
            return UserProfile(
                telegram_user_id=user.telegram_user_id,
                username=user.username,
                language_code=user.language_code,
                timezone=user.timezone,
                role_title=user.role_title,
                experience_level=user.experience_level,
                remote_only=user.remote_only,
                locations=tuple(user.preferred_locations or ()),
                employment_types=tuple(user.employment_types or ()),
                skills=skills,
                categories=categories,
                salary_min=user.salary_min,
                salary_currency=user.salary_currency,
                notifications_enabled=user.notifications_enabled,
                quiet_hours_start=user.quiet_hours_start,
                quiet_hours_end=user.quiet_hours_end,
            )

    async def update_profile(self, profile: UserProfile) -> UserProfile:
        async with self._sessions.begin() as session:
            user = await self._user(session, profile.telegram_user_id)
            if user is None:
                raise LookupError("Telegram profile not found")
            user.username = profile.username
            user.language_code = profile.language_code[:10]
            user.timezone = profile.timezone[:64]
            user.role_title = profile.role_title[:160] if profile.role_title else None
            user.experience_level = profile.experience_level
            user.remote_only = profile.remote_only
            user.preferred_locations = list(dict.fromkeys(profile.locations))[:20]
            user.employment_types = list(dict.fromkeys(profile.employment_types))[:10]
            user.salary_min = profile.salary_min
            user.salary_currency = profile.salary_currency
            user.notifications_enabled = profile.notifications_enabled
            user.quiet_hours_start = profile.quiet_hours_start
            user.quiet_hours_end = profile.quiet_hours_end
            user.last_active_at = datetime.now(UTC)
            await session.execute(delete(UserSkillRecord).where(UserSkillRecord.user_id == user.id))
            await session.execute(
                delete(UserCategoryRecord).where(UserCategoryRecord.user_id == user.id)
            )
            if profile.skills:
                skill_ids = (
                    await session.scalars(
                        select(SkillRecord.id).where(
                            func.lower(SkillRecord.name).in_(
                                [value.casefold() for value in profile.skills]
                            )
                        )
                    )
                ).all()
                session.add_all(
                    UserSkillRecord(user_id=user.id, skill_id=value) for value in skill_ids
                )
            if profile.categories:
                category_ids = (
                    await session.scalars(
                        select(CategoryRecord.id).where(CategoryRecord.slug.in_(profile.categories))
                    )
                ).all()
                session.add_all(
                    UserCategoryRecord(user_id=user.id, category_id=value) for value in category_ids
                )
        updated = await self.get_profile(profile.telegram_user_id)
        if updated is None:
            raise RuntimeError("profile disappeared after update")
        return updated

    async def delete_user_data(self, telegram_user_id: int) -> bool:
        async with self._sessions.begin() as session:
            deleted_id = await session.scalar(
                delete(TelegramUserRecord)
                .where(TelegramUserRecord.telegram_user_id == telegram_user_id)
                .returning(TelegramUserRecord.id)
            )
            return deleted_id is not None

    def _job_conditions(self, query: JobSearchQuery) -> list[Any]:
        conditions: list[Any] = [
            JobRecord.status.in_(VISIBLE_JOB_STATUSES),
            or_(JobRecord.deadline.is_(None), JobRecord.deadline >= date.today()),
        ]
        if query.text:
            pattern = f"%{query.text.replace('%', '').replace('_', '')}%"
            conditions.append(
                or_(
                    JobRecord.title.ilike(pattern),
                    CompanyRecord.name.ilike(pattern),
                    JobRecord.description.ilike(pattern),
                    JobRecord.purpose.ilike(pattern),
                )
            )
        if query.categories:
            conditions.append(CategoryRecord.slug.in_(query.categories))
        if query.skills:
            conditions.append(
                select(JobSkillRecord.job_id)
                .join(SkillRecord, SkillRecord.id == JobSkillRecord.skill_id)
                .where(
                    JobSkillRecord.job_id == JobRecord.id,
                    func.lower(SkillRecord.name).in_([value.casefold() for value in query.skills]),
                )
                .exists()
            )
        if query.experience_levels:
            conditions.append(JobRecord.experience_level.in_(query.experience_levels))
        if query.entry_level_only:
            conditions.append(
                or_(
                    JobRecord.experience_level.in_(("internship", "entry", "junior")),
                    JobRecord.employment_type == "internship",
                    CategoryRecord.slug == "internship",
                )
            )
        if query.locations:
            location_filters = [
                JobRecord.normalized_location.ilike(f"%{value.replace('%', '').replace('_', '')}%")
                for value in query.locations
            ]
            conditions.append(or_(*location_filters))
        if query.workplace_types:
            conditions.append(JobRecord.workplace_type.in_(query.workplace_types))
        if query.employment_types:
            conditions.append(JobRecord.employment_type.in_(query.employment_types))
        return conditions

    def _base_jobs(self) -> Any:
        return (
            select(
                JobRecord,
                CompanyRecord.name.label("company_name"),
                CategoryRecord.slug.label("category_slug"),
                CategoryRecord.name.label("category_name"),
                SourceRecord.name.label("source_name"),
            )
            .join(CompanyRecord, CompanyRecord.id == JobRecord.company_id)
            .join(CategoryRecord, CategoryRecord.id == JobRecord.category_id)
            .join(SourceRecord, SourceRecord.id == JobRecord.source_id)
        )

    async def search_jobs(self, query: JobSearchQuery, user_id: int | None = None) -> SearchPage:
        conditions = self._job_conditions(query)
        async with self._sessions() as session:
            count_query = (
                select(func.count(JobRecord.id))
                .join(CompanyRecord, CompanyRecord.id == JobRecord.company_id)
                .join(CategoryRecord, CategoryRecord.id == JobRecord.category_id)
                .where(*conditions)
            )
            total = int(await session.scalar(count_query) or 0)
            rank = cast(ColumnElement[Any], JobRecord.quality_score)
            if query.text:
                term = query.text.casefold()
                rank = (
                    case((func.lower(JobRecord.title) == term, 100), else_=0)
                    + case((JobRecord.title.ilike(f"%{term}%"), 40), else_=0)
                    + case((CompanyRecord.name.ilike(f"%{term}%"), 15), else_=0)
                    + JobRecord.quality_score
                )
            statement = (
                self._base_jobs()
                .where(*conditions)
                .order_by(
                    rank.desc(),
                    JobRecord.posted_at.desc().nullslast(),
                    JobRecord.discovered_at.desc(),
                )
                .offset(max(0, query.offset))
                .limit(max(1, min(query.limit, 20)))
            )
            rows = (await session.execute(statement)).all()
            items = tuple([await self._to_view(session, row, user_id) for row in rows])
            return SearchPage(items, total, max(0, query.offset), query.limit)

    async def get_job(self, job_id: str, user_id: int | None = None) -> JobView | None:
        try:
            identifier = uuid.UUID(job_id)
        except ValueError:
            return None
        async with self._sessions() as session:
            row = (
                await session.execute(
                    self._base_jobs().where(
                        JobRecord.id == identifier,
                        JobRecord.status.in_(VISIBLE_JOB_STATUSES),
                        or_(JobRecord.deadline.is_(None), JobRecord.deadline >= date.today()),
                    )
                )
            ).first()
            return await self._to_view(session, row, user_id) if row else None

    async def _to_view(self, session: AsyncSession, row: Any, user_id: int | None) -> JobView:
        job = row[0]
        skill_rows = (
            await session.execute(
                select(SkillRecord.name, JobSkillRecord.kind)
                .join(JobSkillRecord, JobSkillRecord.skill_id == SkillRecord.id)
                .where(JobSkillRecord.job_id == job.id)
                .order_by(SkillRecord.name)
            )
        ).all()
        saved = False
        if user_id is not None:
            saved = bool(
                await session.scalar(
                    select(SavedJobRecord.job_id)
                    .join(TelegramUserRecord, TelegramUserRecord.id == SavedJobRecord.user_id)
                    .where(
                        TelegramUserRecord.telegram_user_id == user_id,
                        SavedJobRecord.job_id == job.id,
                    )
                )
            )
        return JobView(
            id=str(job.id),
            title=job.title,
            company=row.company_name,
            category_slug=row.category_slug,
            category_name=row.category_name,
            location=job.location,
            workplace_type=job.workplace_type,
            remote_restriction=job.remote_restriction,
            employment_type=job.employment_type,
            experience_level=job.experience_level,
            salary_min=job.salary_min,
            salary_max=job.salary_max,
            salary_currency=job.salary_currency,
            salary_period=job.salary_period,
            purpose=job.purpose,
            description=job.description,
            responsibilities=tuple(job.responsibilities or ()),
            requirements=tuple(job.requirements or ()),
            required_skills=tuple(name for name, kind in skill_rows if kind == "required"),
            preferred_skills=tuple(name for name, kind in skill_rows if kind == "preferred"),
            source_name=row.source_name,
            apply_url=job.canonical_url,
            posted_at=job.posted_at,
            discovered_at=job.discovered_at,
            deadline=job.deadline,
            quality_score=job.quality_score,
            saved=saved,
        )

    async def save_job(self, telegram_user_id: int, job_id: str) -> bool:
        try:
            identifier = uuid.UUID(job_id)
        except ValueError:
            return False
        async with self._sessions.begin() as session:
            user = await self._user(session, telegram_user_id)
            job_exists = await session.scalar(
                select(JobRecord.id).where(JobRecord.id == identifier)
            )
            if user is None or job_exists is None:
                return False
            statement = (
                insert(SavedJobRecord)
                .values(user_id=user.id, job_id=identifier)
                .on_conflict_do_nothing()
                .returning(SavedJobRecord.job_id)
            )
            return (await session.scalar(statement)) is not None

    async def remove_saved_job(self, telegram_user_id: int, job_id: str) -> bool:
        try:
            identifier = uuid.UUID(job_id)
        except ValueError:
            return False
        async with self._sessions.begin() as session:
            user = await self._user(session, telegram_user_id)
            if user is None:
                return False
            deleted_job_id = await session.scalar(
                delete(SavedJobRecord)
                .where(SavedJobRecord.user_id == user.id, SavedJobRecord.job_id == identifier)
                .returning(SavedJobRecord.job_id)
            )
            return deleted_job_id is not None

    async def saved_jobs(self, telegram_user_id: int, offset: int, limit: int) -> SearchPage:
        async with self._sessions() as session:
            user = await self._user(session, telegram_user_id)
            if user is None:
                return SearchPage((), 0, offset, limit)
            visible = and_(
                JobRecord.status.in_(VISIBLE_JOB_STATUSES),
                or_(JobRecord.deadline.is_(None), JobRecord.deadline >= date.today()),
            )
            total = int(
                await session.scalar(
                    select(func.count(SavedJobRecord.job_id))
                    .join(JobRecord, JobRecord.id == SavedJobRecord.job_id)
                    .where(SavedJobRecord.user_id == user.id, visible)
                )
                or 0
            )
            rows = (
                await session.execute(
                    self._base_jobs()
                    .join(SavedJobRecord, SavedJobRecord.job_id == JobRecord.id)
                    .where(SavedJobRecord.user_id == user.id, visible)
                    .order_by(SavedJobRecord.saved_at.desc())
                    .offset(max(0, offset))
                    .limit(limit)
                )
            ).all()
            items = tuple(
                [await self._to_view(session, row, telegram_user_id) for row in rows]
            )
            return SearchPage(items, total, max(0, offset), limit)

    async def create_alert(
        self,
        telegram_user_id: int,
        name: str,
        query: JobSearchQuery,
        frequency: str,
        minimum_match_score: int,
    ) -> JobAlert:
        if frequency not in {"immediate", "hourly", "daily"}:
            raise ValueError("unsupported alert frequency")
        async with self._sessions.begin() as session:
            user = await self._user(session, telegram_user_id)
            if user is None:
                raise LookupError("Telegram profile not found")
            record = JobAlertRecord(
                user_id=user.id,
                name=name,
                filters=_query_payload(query),
                frequency=frequency,
                minimum_match_score=minimum_match_score,
            )
            session.add(record)
            await session.flush()
            return JobAlert(str(record.id), name, query, frequency, True, minimum_match_score)

    async def list_alerts(self, telegram_user_id: int) -> tuple[JobAlert, ...]:
        async with self._sessions() as session:
            rows = (
                await session.scalars(
                    select(JobAlertRecord)
                    .join(TelegramUserRecord, TelegramUserRecord.id == JobAlertRecord.user_id)
                    .where(TelegramUserRecord.telegram_user_id == telegram_user_id)
                    .order_by(JobAlertRecord.created_at.desc())
                )
            ).all()
            return tuple(
                JobAlert(
                    str(row.id),
                    row.name,
                    _query_from_payload(row.filters),
                    row.frequency,
                    row.enabled,
                    row.minimum_match_score,
                )
                for row in rows
            )

    async def remove_alert(self, telegram_user_id: int, alert_id: str) -> bool:
        try:
            identifier = uuid.UUID(alert_id)
        except ValueError:
            return False
        async with self._sessions.begin() as session:
            user = await self._user(session, telegram_user_id)
            if user is None:
                return False
            deleted_alert_id = await session.scalar(
                delete(JobAlertRecord)
                .where(JobAlertRecord.id == identifier, JobAlertRecord.user_id == user.id)
                .returning(JobAlertRecord.id)
            )
            return deleted_alert_id is not None

    async def materialize_alert_deliveries(self, *, now: datetime, limit: int) -> int:
        """Create idempotent outbox rows for due alert/job pairs."""
        bounded_limit = max(1, min(limit, 1000))
        inserted = 0
        async with self._sessions.begin() as session:
            alert_rows = (
                await session.execute(
                    select(JobAlertRecord, TelegramUserRecord)
                    .join(TelegramUserRecord, TelegramUserRecord.id == JobAlertRecord.user_id)
                    .where(
                        JobAlertRecord.enabled.is_(True),
                        TelegramUserRecord.notifications_enabled.is_(True),
                    )
                    .order_by(JobAlertRecord.last_dispatched_at.asc().nullsfirst())
                    .limit(200)
                )
            ).all()
            for alert, user in alert_rows:
                if inserted >= bounded_limit:
                    break
                interval = {
                    "immediate": timedelta(0),
                    "hourly": timedelta(hours=1),
                    "daily": timedelta(days=1),
                }.get(alert.frequency)
                if interval is None:
                    continue
                if alert.last_dispatched_at and now < alert.last_dispatched_at + interval:
                    continue

                query = _query_from_payload(alert.filters)
                conditions = self._job_conditions(query)
                since = alert.last_dispatched_at or alert.created_at
                remaining = bounded_limit - inserted
                candidates = (
                    await session.execute(
                        select(JobRecord.id, JobRecord.discovered_at)
                        .join(CompanyRecord, CompanyRecord.id == JobRecord.company_id)
                        .join(CategoryRecord, CategoryRecord.id == JobRecord.category_id)
                        .where(
                            *conditions,
                            JobRecord.discovered_at >= since,
                            ~select(NotificationDeliveryRecord.id)
                            .where(
                                NotificationDeliveryRecord.alert_id == alert.id,
                                NotificationDeliveryRecord.job_id == JobRecord.id,
                            )
                            .exists(),
                        )
                        .order_by(JobRecord.discovered_at.asc(), JobRecord.id.asc())
                        .limit(remaining + 1)
                    )
                ).all()
                has_more = len(candidates) > remaining
                for job_id, _ in candidates[:remaining]:
                    statement = (
                        insert(NotificationDeliveryRecord)
                        .values(
                            alert_id=alert.id,
                            job_id=job_id,
                            telegram_user_id=user.telegram_user_id,
                            match_score=100,
                            match_explanation={"basis": "alert_filters"},
                            status="pending",
                            deliver_after=now,
                        )
                        .on_conflict_do_nothing(
                            index_elements=[
                                NotificationDeliveryRecord.alert_id,
                                NotificationDeliveryRecord.job_id,
                            ]
                        )
                        .returning(NotificationDeliveryRecord.id)
                    )
                    if await session.scalar(statement) is not None:
                        inserted += 1
                if not has_more:
                    alert.last_dispatched_at = now
        return inserted

    async def claim_alert_deliveries(
        self,
        *,
        worker_id: str,
        limit: int,
        lease_seconds: int,
        minimum_interval_minutes: int,
        now: datetime,
    ) -> tuple[AlertDelivery, ...]:
        claimed_ids: list[uuid.UUID] = []
        lease_until = now + timedelta(seconds=max(30, lease_seconds))
        async with self._sessions.begin() as session:
            records = (
                await session.scalars(
                    select(NotificationDeliveryRecord)
                    .where(
                        NotificationDeliveryRecord.status.in_(
                            ("pending", "retry", "deferred", "processing")
                        ),
                        NotificationDeliveryRecord.deliver_after <= now,
                        or_(
                            NotificationDeliveryRecord.next_attempt_at.is_(None),
                            NotificationDeliveryRecord.next_attempt_at <= now,
                        ),
                        or_(
                            NotificationDeliveryRecord.claimed_until.is_(None),
                            NotificationDeliveryRecord.claimed_until < now,
                        ),
                    )
                    .order_by(
                        NotificationDeliveryRecord.next_attempt_at.asc().nullsfirst(),
                        NotificationDeliveryRecord.created_at.asc(),
                    )
                    .with_for_update(skip_locked=True)
                    .limit(max(1, min(limit, 200)))
                )
            ).all()
            for record in records:
                record.status = "processing"
                record.claimed_by = worker_id[:120]
                record.claimed_until = lease_until
                record.attempt_count += 1
                claimed_ids.append(record.id)

        deliveries: list[AlertDelivery] = []
        async with self._sessions() as session:
            for notification_id in claimed_ids:
                context = (
                    await session.execute(
                        select(
                            NotificationDeliveryRecord,
                            JobAlertRecord,
                            TelegramUserRecord,
                        )
                        .join(
                            JobAlertRecord,
                            JobAlertRecord.id == NotificationDeliveryRecord.alert_id,
                        )
                        .join(TelegramUserRecord, TelegramUserRecord.id == JobAlertRecord.user_id)
                        .where(
                            NotificationDeliveryRecord.id == notification_id,
                            NotificationDeliveryRecord.status == "processing",
                            NotificationDeliveryRecord.claimed_by == worker_id[:120],
                        )
                    )
                ).first()
                if context is None:
                    continue
                notification, alert, user = context
                job_row = (
                    await session.execute(
                        self._base_jobs().where(JobRecord.id == notification.job_id)
                    )
                ).first()
                if job_row is None:
                    continue
                last_notified_at = await session.scalar(
                    select(func.max(NotificationDeliveryRecord.sent_at)).where(
                        NotificationDeliveryRecord.telegram_user_id == user.telegram_user_id,
                        NotificationDeliveryRecord.status == "sent",
                    )
                )
                deliveries.append(
                    AlertDelivery(
                        notification_id=str(notification.id),
                        alert_id=str(alert.id),
                        telegram_user_id=user.telegram_user_id,
                        job=await self._to_view(session, job_row, user.telegram_user_id),
                        timezone=user.timezone,
                        quiet_hours_start=user.quiet_hours_start,
                        quiet_hours_end=user.quiet_hours_end,
                        last_notified_at=last_notified_at,
                        minimum_interval_minutes=max(0, minimum_interval_minutes),
                        attempt_count=notification.attempt_count,
                    )
                )
        return tuple(deliveries)

    async def defer_alert_delivery(
        self,
        notification_id: str,
        *,
        worker_id: str,
        next_attempt_at: datetime,
        reason: str,
    ) -> None:
        await self._transition_delivery(
            notification_id,
            worker_id=worker_id,
            status="deferred",
            next_attempt_at=next_attempt_at,
            error=reason,
        )

    async def complete_alert_delivery(
        self,
        notification_id: str,
        *,
        worker_id: str,
        telegram_message_id: int,
        delivered_at: datetime,
    ) -> None:
        try:
            identifier = uuid.UUID(notification_id)
        except ValueError:
            return
        async with self._sessions.begin() as session:
            record = await session.scalar(
                select(NotificationDeliveryRecord)
                .where(
                    NotificationDeliveryRecord.id == identifier,
                    NotificationDeliveryRecord.status == "processing",
                    NotificationDeliveryRecord.claimed_by == worker_id[:120],
                )
                .with_for_update()
            )
            if record is None:
                return
            record.status = "sent"
            record.telegram_message_id = telegram_message_id
            record.sent_at = delivered_at
            record.next_attempt_at = None
            record.claimed_by = None
            record.claimed_until = None
            record.last_error_code = None

    async def fail_alert_delivery(
        self,
        notification_id: str,
        *,
        worker_id: str,
        next_attempt_at: datetime,
        error: str,
        terminal: bool,
    ) -> None:
        await self._transition_delivery(
            notification_id,
            worker_id=worker_id,
            status="failed" if terminal else "retry",
            next_attempt_at=None if terminal else next_attempt_at,
            error=error,
        )

    async def _transition_delivery(
        self,
        notification_id: str,
        *,
        worker_id: str,
        status: str,
        next_attempt_at: datetime | None,
        error: str,
    ) -> None:
        try:
            identifier = uuid.UUID(notification_id)
        except ValueError:
            return
        async with self._sessions.begin() as session:
            record = await session.scalar(
                select(NotificationDeliveryRecord)
                .where(
                    NotificationDeliveryRecord.id == identifier,
                    NotificationDeliveryRecord.status == "processing",
                    NotificationDeliveryRecord.claimed_by == worker_id[:120],
                )
                .with_for_update()
            )
            if record is None:
                return
            record.status = status
            record.next_attempt_at = next_attempt_at
            record.last_error_code = error[:80]
            record.claimed_by = None
            record.claimed_until = None

    async def system_statistics(self) -> dict[str, int]:
        async with self._sessions() as session:
            values = {
                "jobs_collected": select(func.count(JobRecord.id)),
                "jobs_published": select(func.count(JobRecord.id)).where(
                    JobRecord.status == "published"
                ),
                "jobs_today": select(func.count(JobRecord.id)).where(
                    JobRecord.discovered_at
                    >= datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
                ),
                "users": select(func.count(TelegramUserRecord.id)),
                "active_users": select(func.count(TelegramUserRecord.id)).where(
                    TelegramUserRecord.last_active_at
                    >= datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
                ),
                "alerts": select(func.count(JobAlertRecord.id)).where(
                    JobAlertRecord.enabled.is_(True)
                ),
                "notifications": select(func.count(NotificationDeliveryRecord.id)).where(
                    NotificationDeliveryRecord.status == "sent"
                ),
                "failed_jobs": select(func.count(JobRecord.id)).where(JobRecord.status == "failed"),
                "duplicates": select(func.count(DuplicateMatchRecord.id)),
                "collection_runs": select(func.count(CollectionRunRecord.id)),
                "channel_posts": select(func.count(TelegramPostRecord.id)).where(
                    TelegramPostRecord.status == "sent"
                ),
            }
            return {
                name: int(await session.scalar(statement) or 0)
                for name, statement in values.items()
            }
