from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter

from job_aggregator.application.ports import JobSource, PipelineRepository, TelegramGateway
from job_aggregator.application.processor import process_raw_job
from job_aggregator.domain.models import DuplicateDecision, TelegramMessage
from job_aggregator.domain.policies import PostingRules, detect_duplicate
from job_aggregator.infrastructure.db.repository import (
    IdentityConflict,
    SqlAlchemyPipelineRepository,
)
from job_aggregator.infrastructure.telegram import format_job


@dataclass(slots=True)
class CollectionSummary:
    discovered: int = 0
    stored: int = 0
    duplicates: int = 0
    failed: int = 0


async def collect_source(
    source: JobSource,
    repository: PipelineRepository,
    rules: PostingRules,
    *,
    limit: int = 100,
    max_age_days: int = 45,
) -> CollectionSummary:
    run_id = await repository.begin_collection(source.key)
    summary = CollectionSummary()
    cutoff = datetime.now(UTC) - timedelta(days=max_age_days)
    fatal_error: str | None = None
    try:
        health = await source.health_check()
        if not health.healthy:
            raise RuntimeError(f"source health check failed: {health.detail}")
        async for reference in source.discover_jobs():
            if summary.discovered >= limit:
                break
            started = time.monotonic()
            summary.discovered += 1
            raw_id: str | None = None
            try:
                raw = source.normalize_job(await source.fetch_job(reference))
                errors = source.validate(raw)
                if errors:
                    raise ValueError(",".join(errors))
                raw_id, created = await repository.save_raw(run_id, raw)
                if not created:
                    summary.duplicates += 1
                    continue
                if raw.posted_at and raw.posted_at < cutoff:
                    await repository.mark_raw_status(raw_id, "stale")
                    await repository.log_event(
                        "job_stale",
                        source=source.key,
                        entity_id=raw_id,
                        metadata={"posted_at": raw.posted_at.isoformat()},
                    )
                    continue
                job = process_raw_job(raw, source_name=source.name)
                existing = await repository.find_duplicate(job)
                if existing:
                    duplicate = detect_duplicate(job, existing)
                    await repository.record_duplicate(raw_id, duplicate)
                    if duplicate.decision == DuplicateDecision.EXACT:
                        summary.duplicates += 1
                        continue
                reasons = rules.rejection_reasons(job)
                message = format_job(job) if not reasons else None
                try:
                    job_id, status = await repository.save_job_and_outbox(
                        raw_id, job, message, reasons
                    )
                except IdentityConflict:
                    summary.duplicates += 1
                    continue
                summary.stored += 1
                await repository.log_event(
                    "job_processed",
                    source=source.key,
                    entity_id=job_id,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    metadata={"status": status, "quality_score": job.quality_score},
                )
            except Exception as exc:
                summary.failed += 1
                if raw_id:
                    await repository.mark_raw_status(raw_id, "failed", type(exc).__name__)
                await repository.log_event(
                    "job_processing_failed",
                    source=source.key,
                    entity_id=raw_id,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    error=f"{type(exc).__name__}: {exc}",
                )
    except Exception as exc:
        fatal_error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        await repository.finish_collection(
            run_id,
            discovered=summary.discovered,
            stored=summary.stored,
            duplicates=summary.duplicates,
            failed=summary.failed,
            error=fatal_error,
        )
    return summary


async def publish_outbox(
    repository: SqlAlchemyPipelineRepository,
    gateway: TelegramGateway,
    *,
    worker_id: str,
    limit: int = 10,
) -> tuple[int, int]:
    sent = failed = 0
    for item in await repository.claim_outbox(worker_id, limit=limit):
        message = TelegramMessage(item.text, item.apply_url)
        try:
            chat_id, message_id = await gateway.send(item.chat_id, message)
            await repository.mark_outbox_sent(item.id, chat_id, message_id)
            sent += 1
        except TelegramRetryAfter:
            await repository.mark_outbox_failed(item.id, "telegram_rate_limited", ambiguous=False)
            failed += 1
        except TelegramNetworkError:
            # Telegram may have accepted the message before the connection failed.
            await repository.mark_outbox_failed(
                item.id, "telegram_delivery_ambiguous", ambiguous=True
            )
            failed += 1
        except Exception as exc:
            await repository.mark_outbox_failed(item.id, type(exc).__name__, ambiguous=False)
            failed += 1
    return sent, failed
