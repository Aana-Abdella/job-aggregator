from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from job_aggregator.application.discovery import (
    AlertDelivery,
    JobDiscoveryRepository,
    JobView,
)


class AlertTelegramGateway(Protocol):
    async def send_alert(self, telegram_user_id: int, job: JobView) -> int: ...


def in_quiet_hours(delivery: AlertDelivery, now: datetime) -> bool:
    if delivery.quiet_hours_start is None or delivery.quiet_hours_end is None:
        return False
    try:
        timezone: tzinfo = ZoneInfo(delivery.timezone)
    except ZoneInfoNotFoundError:
        timezone = UTC
    local_time = now.astimezone(timezone).time().replace(tzinfo=None)
    start = delivery.quiet_hours_start
    end = delivery.quiet_hours_end
    if start == end:
        return False
    if start < end:
        return start <= local_time < end
    return local_time >= start or local_time < end


def next_quiet_hours_end(delivery: AlertDelivery, now: datetime) -> datetime:
    try:
        timezone: tzinfo = ZoneInfo(delivery.timezone)
    except ZoneInfoNotFoundError:
        timezone = UTC
    local_now = now.astimezone(timezone)
    end = delivery.quiet_hours_end
    if end is None:
        return now
    candidate = local_now.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if candidate <= local_now:
        candidate += timedelta(days=1)
    return candidate.astimezone(UTC)


def notification_throttled(delivery: AlertDelivery, now: datetime) -> bool:
    if delivery.last_notified_at is None or delivery.minimum_interval_minutes <= 0:
        return False
    return now < delivery.last_notified_at + timedelta(minutes=delivery.minimum_interval_minutes)


@dataclass(frozen=True, slots=True)
class AlertRunResult:
    materialized: int = 0
    claimed: int = 0
    delivered: int = 0
    deferred: int = 0
    failed: int = 0


class AlertDeliveryWorkflow:
    def __init__(
        self,
        repository: JobDiscoveryRepository,
        telegram: AlertTelegramGateway,
        *,
        worker_id: str,
        minimum_interval_minutes: int = 5,
        max_attempts: int = 5,
    ) -> None:
        self._repository = repository
        self._telegram = telegram
        self._worker_id = worker_id
        self._minimum_interval_minutes = minimum_interval_minutes
        self._max_attempts = max_attempts

    async def run(self, *, limit: int = 50, lease_seconds: int = 120) -> AlertRunResult:
        now = datetime.now(UTC)
        bounded_limit = max(1, min(limit, 200))
        materialized = await self._repository.materialize_alert_deliveries(
            now=now, limit=bounded_limit * 4
        )
        deliveries = await self._repository.claim_alert_deliveries(
            worker_id=self._worker_id,
            limit=bounded_limit,
            lease_seconds=lease_seconds,
            minimum_interval_minutes=self._minimum_interval_minutes,
            now=now,
        )
        delivered = deferred = failed = 0
        for delivery in deliveries:
            if in_quiet_hours(delivery, now):
                await self._repository.defer_alert_delivery(
                    delivery.notification_id,
                    worker_id=self._worker_id,
                    next_attempt_at=next_quiet_hours_end(delivery, now),
                    reason="quiet_hours",
                )
                deferred += 1
                continue
            if notification_throttled(delivery, now):
                assert delivery.last_notified_at is not None
                await self._repository.defer_alert_delivery(
                    delivery.notification_id,
                    worker_id=self._worker_id,
                    next_attempt_at=delivery.last_notified_at
                    + timedelta(minutes=delivery.minimum_interval_minutes),
                    reason="user_notification_throttle",
                )
                deferred += 1
                continue
            try:
                message_id = await self._telegram.send_alert(
                    delivery.telegram_user_id, delivery.job
                )
            except Exception as exc:
                delay = min(3600, 30 * (2 ** min(delivery.attempt_count, 7)))
                await self._repository.fail_alert_delivery(
                    delivery.notification_id,
                    worker_id=self._worker_id,
                    next_attempt_at=now + timedelta(seconds=delay),
                    error=f"{type(exc).__name__}: {exc}"[:500],
                    terminal=delivery.attempt_count >= self._max_attempts,
                )
                failed += 1
                continue
            await self._repository.complete_alert_delivery(
                delivery.notification_id,
                worker_id=self._worker_id,
                telegram_message_id=message_id,
                delivered_at=now,
            )
            delivered += 1
        return AlertRunResult(materialized, len(deliveries), delivered, deferred, failed)
