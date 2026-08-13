from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_aggregator.infrastructure.db.models import (
    AdminAuditRecord,
    CategoryRecord,
    CompanyRecord,
    JobRecord,
    NotificationDeliveryRecord,
    RawJobRecord,
    SkillRecord,
    SourceRecord,
    TelegramPostRecord,
)


class SqlAlchemyOperationsRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def categories(self) -> list[dict[str, Any]]:
        async with self._sessions() as session:
            rows = (
                await session.execute(
                    select(
                        CategoryRecord.slug,
                        CategoryRecord.name,
                        func.count(JobRecord.id).label("job_count"),
                    )
                    .outerjoin(JobRecord, JobRecord.category_id == CategoryRecord.id)
                    .where(CategoryRecord.is_active.is_(True))
                    .group_by(CategoryRecord.id)
                    .order_by(CategoryRecord.sort_order, CategoryRecord.name)
                )
            ).all()
            return [
                {"slug": row.slug, "name": row.name, "job_count": int(row.job_count)}
                for row in rows
            ]

    async def skills(self, search: str | None, limit: int) -> list[dict[str, Any]]:
        async with self._sessions() as session:
            statement = select(SkillRecord.slug, SkillRecord.name, SkillRecord.skill_group).where(
                SkillRecord.is_active.is_(True)
            )
            if search:
                escaped = search.replace("%", "").replace("_", "")
                statement = statement.where(SkillRecord.name.ilike(f"%{escaped}%"))
            rows = (await session.execute(statement.order_by(SkillRecord.name).limit(limit))).all()
            return [
                {"slug": row.slug, "name": row.name, "group": row.skill_group}
                for row in rows
            ]

    async def sources(self, *, include_disabled: bool = False) -> list[dict[str, Any]]:
        async with self._sessions() as session:
            statement = select(SourceRecord).order_by(SourceRecord.name)
            if not include_disabled:
                statement = statement.where(SourceRecord.enabled.is_(True))
            rows = (await session.scalars(statement)).all()
            return [
                {
                    "key": row.key,
                    "name": row.name,
                    "base_url": row.base_url,
                    "kind": row.kind,
                    "enabled": row.enabled,
                    "last_success_at": row.last_success_at,
                    "last_failure_at": row.last_failure_at,
                    "consecutive_failures": row.consecutive_failures,
                }
                for row in rows
            ]

    async def admin_jobs(self, status: str | None, offset: int, limit: int) -> dict[str, Any]:
        async with self._sessions() as session:
            conditions = [JobRecord.status == status] if status else []
            total = int(
                await session.scalar(select(func.count(JobRecord.id)).where(*conditions)) or 0
            )
            rows = (
                await session.execute(
                    select(JobRecord, CompanyRecord.name.label("company"))
                    .join(CompanyRecord, CompanyRecord.id == JobRecord.company_id)
                    .where(*conditions)
                    .order_by(JobRecord.discovered_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
            return {
                "items": [
                    {
                        "id": str(row[0].id),
                        "title": row[0].title,
                        "company": row.company,
                        "status": row[0].status,
                        "quality_score": row[0].quality_score,
                        "source_url": row[0].source_url,
                        "discovered_at": row[0].discovered_at,
                    }
                    for row in rows
                ],
                "total": total,
                "offset": offset,
                "limit": limit,
            }

    async def set_source_enabled(
        self,
        key: str,
        enabled: bool,
        *,
        actor: str,
        reason: str | None,
        correlation_id: uuid.UUID,
    ) -> bool:
        async with self._sessions.begin() as session:
            source = await session.scalar(
                select(SourceRecord).where(SourceRecord.key == key).with_for_update()
            )
            if source is None:
                return False
            previous = source.enabled
            source.enabled = enabled
            session.add(
                AdminAuditRecord(
                    actor=actor,
                    action="source.set_enabled",
                    target_type="source",
                    target_id=key,
                    reason=reason,
                    correlation_id=correlation_id,
                    metadata_json={"before": previous, "after": enabled},
                )
            )
            return True

    async def requeue(
        self,
        entity_type: str,
        entity_id: str,
        *,
        actor: str,
        reason: str,
        correlation_id: uuid.UUID,
    ) -> bool:
        try:
            identifier = uuid.UUID(entity_id)
        except ValueError:
            return False
        async with self._sessions.begin() as session:
            before: str
            if entity_type == "raw_job":
                record = await session.get(RawJobRecord, identifier, with_for_update=True)
                if record is None or record.processing_status not in {
                    "failed",
                    "probable_duplicate",
                }:
                    return False
                before = record.processing_status
                record.processing_status = "staged"
                record.next_attempt_at = datetime.now(UTC)
                record.last_error_code = None
            elif entity_type == "telegram_post":
                post = await session.get(TelegramPostRecord, identifier, with_for_update=True)
                if post is None or post.status not in {"failed", "delivery_unknown"}:
                    return False
                before = post.status
                post.status = "retry"
                post.next_attempt_at = datetime.now(UTC)
                post.claimed_by = None
                post.claimed_until = None
            elif entity_type == "notification_delivery":
                delivery = await session.get(
                    NotificationDeliveryRecord, identifier, with_for_update=True
                )
                if delivery is None or delivery.status != "failed":
                    return False
                before = delivery.status
                delivery.status = "retry"
                delivery.next_attempt_at = datetime.now(UTC)
                delivery.claimed_by = None
                delivery.claimed_until = None
            else:
                return False
            session.add(
                AdminAuditRecord(
                    actor=actor,
                    action="processing.requeue",
                    target_type=entity_type,
                    target_id=entity_id,
                    reason=reason,
                    correlation_id=correlation_id,
                    metadata_json={"before": before, "after": "retry"},
                )
            )
            return True