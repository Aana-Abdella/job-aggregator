from __future__ import annotations

from datetime import UTC, datetime, time
from decimal import Decimal

import pytest

from job_aggregator.application.alerts import (
    AlertDeliveryWorkflow,
    in_quiet_hours,
    next_quiet_hours_end,
    notification_throttled,
)
from job_aggregator.application.discovery import (
    AlertDelivery,
    JobView,
    MatchConfiguration,
    UserProfile,
    calculate_match,
    parse_search_query,
)
from job_aggregator.infrastructure.bot import BOT_COMMANDS
from job_aggregator.infrastructure.bot_ui import (
    CallbackPayload,
    callback,
    format_job_detail,
    job_keyboard,
)
from job_aggregator.infrastructure.db.discovery_repository import _query_from_payload


def job_view(**overrides: object) -> JobView:
    values: dict[str, object] = {
        "id": "d27bd2f9-bf98-47e2-acb4-7a01ae0c3dc2",
        "title": "Frontend Developer",
        "company": "Example Co",
        "category_slug": "frontend-development",
        "category_name": "Frontend Development",
        "location": "Remote - Europe",
        "workplace_type": "remote",
        "remote_restriction": "Europe",
        "employment_type": "full_time",
        "experience_level": "senior",
        "salary_min": Decimal("1500"),
        "salary_max": Decimal("2500"),
        "salary_currency": "USD",
        "salary_period": "month",
        "purpose": "Build accessible web applications.",
        "description": "A role description that remains in the database.",
        "responsibilities": ("Build interfaces",),
        "requirements": ("Strong frontend fundamentals",),
        "required_skills": ("React", "TypeScript"),
        "preferred_skills": ("Docker",),
        "source_name": "Remotive",
        "apply_url": "https://example.test/jobs/42",
        "posted_at": datetime.now(UTC),
        "discovered_at": datetime.now(UTC),
        "deadline": None,
        "quality_score": 90,
        "saved": False,
    }
    values.update(overrides)
    return JobView(**values)  # type: ignore[arg-type]


def match_configuration() -> MatchConfiguration:
    return MatchConfiguration(
        weights={
            "skills": 40,
            "role": 20,
            "experience": 15,
            "location": 10,
            "employment_type": 5,
            "freshness": 5,
            "other": 5,
        },
        thresholds={"excellent": 90, "good": 75, "possible": 60},
    )


def test_search_parser_and_match_scoring_use_structured_preferences() -> None:
    query = parse_search_query("senior remote frontend React full-time jobs")
    assert query.text is None
    assert query.categories == ("frontend-development",)
    assert query.skills == ("React",)
    assert query.experience_levels == ("senior",)
    assert query.workplace_types == ("remote",)
    assert query.employment_types == ("full_time",)

    profile = UserProfile(
        telegram_user_id=42,
        role_title="Frontend Developer",
        experience_level="senior",
        remote_only=True,
        employment_types=("full_time",),
        skills=("React", "TypeScript"),
    )
    result = calculate_match(job_view(), profile, match_configuration())
    assert result.score == 100
    assert result.label == "Excellent Match"
    assert result.missing == ()


def test_persisted_alert_filters_are_bounded_and_type_checked() -> None:
    query = _query_from_payload(
        {
            "text": 123,
            "categories": ["frontend-development", 7],
            "skills": "React",
            "entry_level_only": "yes",
            "offset": -20,
            "limit": 999,
            "unknown": "ignored",
        }
    )
    assert query.text is None
    assert query.categories == ("frontend-development",)
    assert query.skills == ()
    assert query.entry_level_only is False
    assert query.offset == 0
    assert query.limit == 20


def test_callback_payloads_are_bounded_and_job_text_escapes_external_content() -> None:
    encoded = callback("job", "view", "d27bd2f9-bf98-47e2-acb4-7a01ae0c3dc2")
    assert len(encoded.encode()) <= 64
    assert CallbackPayload.decode(encoded) == CallbackPayload(
        "job", "view", "d27bd2f9-bf98-47e2-acb4-7a01ae0c3dc2"
    )
    assert CallbackPayload.decode("unknown:view:1") is None
    assert CallbackPayload.decode("job:view") is None
    with pytest.raises(ValueError):
        callback("job", "view", "x" * 60)

    job = job_view(title="<script>alert(1)</script>", company="A & B")
    text = format_job_detail(job)
    assert "<script>" not in text
    assert "&lt;script&gt;" in text
    assert "A &amp; B" in text
    assert job.apply_url not in text
    keyboard = job_keyboard(job)
    assert keyboard.inline_keyboard[0][0].url == job.apply_url


def test_bot_command_menu_covers_the_public_command_contract() -> None:
    commands = {item.command for item in BOT_COMMANDS}
    assert {
        "start",
        "help",
        "jobs",
        "latest",
        "search",
        "remote",
        "frontend",
        "backend",
        "fullstack",
        "devops",
        "web3",
        "internship",
        "subscribe",
        "unsubscribe",
    } <= commands


def test_quiet_hours_support_overnight_windows_and_invalid_timezones() -> None:
    now = datetime(2026, 8, 13, 22, 30, tzinfo=UTC)
    delivery = alert_delivery(
        timezone="UTC",
        quiet_hours_start=time(22, 0),
        quiet_hours_end=time(7, 0),
    )
    assert in_quiet_hours(delivery, now)
    assert next_quiet_hours_end(delivery, now) == datetime(2026, 8, 14, 7, 0, tzinfo=UTC)
    assert in_quiet_hours(
        alert_delivery(
            timezone="Invalid/Timezone",
            quiet_hours_start=time(22, 0),
            quiet_hours_end=time(23, 0),
        ),
        now,
    )

    throttled = alert_delivery(
        last_notified_at=now,
        minimum_interval_minutes=10,
    )
    assert notification_throttled(throttled, now)


def alert_delivery(**overrides: object) -> AlertDelivery:
    values: dict[str, object] = {
        "notification_id": "notification-1",
        "alert_id": "alert-1",
        "telegram_user_id": 42,
        "job": job_view(),
        "timezone": "UTC",
        "quiet_hours_start": None,
        "quiet_hours_end": None,
        "last_notified_at": None,
        "minimum_interval_minutes": 0,
        "attempt_count": 1,
    }
    values.update(overrides)
    return AlertDelivery(**values)  # type: ignore[arg-type]


class FakeAlertRepository:
    def __init__(self, deliveries: tuple[AlertDelivery, ...]) -> None:
        self.deliveries = deliveries
        self.completed: list[tuple[str, int]] = []
        self.deferred: list[tuple[str, str]] = []
        self.failed: list[tuple[str, bool]] = []

    async def materialize_alert_deliveries(self, *, now: datetime, limit: int) -> int:
        return len(self.deliveries)

    async def claim_alert_deliveries(self, **_: object) -> tuple[AlertDelivery, ...]:
        return self.deliveries

    async def complete_alert_delivery(
        self,
        notification_id: str,
        *,
        worker_id: str,
        telegram_message_id: int,
        delivered_at: datetime,
    ) -> None:
        self.completed.append((notification_id, telegram_message_id))

    async def defer_alert_delivery(
        self,
        notification_id: str,
        *,
        worker_id: str,
        next_attempt_at: datetime,
        reason: str,
    ) -> None:
        self.deferred.append((notification_id, reason))

    async def fail_alert_delivery(
        self,
        notification_id: str,
        *,
        worker_id: str,
        next_attempt_at: datetime,
        error: str,
        terminal: bool,
    ) -> None:
        self.failed.append((notification_id, terminal))


class FakeAlertGateway:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.recipients: list[int] = []

    async def send_alert(self, telegram_user_id: int, job: JobView) -> int:
        self.recipients.append(telegram_user_id)
        if self.fail:
            raise RuntimeError("Telegram unavailable")
        return 321


@pytest.mark.asyncio
async def test_alert_workflow_completes_successful_delivery() -> None:
    repository = FakeAlertRepository((alert_delivery(),))
    gateway = FakeAlertGateway()
    result = await AlertDeliveryWorkflow(
        repository,  # type: ignore[arg-type]
        gateway,
        worker_id="test-worker",
    ).run()

    assert result.materialized == 1
    assert result.claimed == 1
    assert result.delivered == 1
    assert result.failed == 0
    assert gateway.recipients == [42]
    assert repository.completed == [("notification-1", 321)]


@pytest.mark.asyncio
async def test_alert_workflow_marks_terminal_failure_at_attempt_limit() -> None:
    repository = FakeAlertRepository((alert_delivery(attempt_count=5),))
    result = await AlertDeliveryWorkflow(
        repository,  # type: ignore[arg-type]
        FakeAlertGateway(fail=True),
        worker_id="test-worker",
        max_attempts=5,
    ).run()

    assert result.failed == 1
    assert result.delivered == 0
    assert repository.failed == [("notification-1", True)]
