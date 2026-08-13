from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from job_aggregator.domain.models import DuplicateResult, ProcessedJob, RawJob, TelegramMessage
from job_aggregator.domain.policies import ExistingIdentity


@dataclass(frozen=True, slots=True)
class SourceHealth:
    healthy: bool
    checked_at: datetime
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class JobReference:
    external_id: str
    payload: dict[str, object]


class JobSource(Protocol):
    key: str
    name: str

    def discover_jobs(
        self, cursor: dict[str, object] | None = None
    ) -> AsyncIterator[JobReference]: ...
    async def fetch_job(self, reference: JobReference) -> RawJob: ...
    def normalize_job(self, raw_job: RawJob) -> RawJob: ...
    def validate(self, raw_job: RawJob) -> list[str]: ...
    async def health_check(self) -> SourceHealth: ...


class AIProcessor(Protocol):
    provider_name: str

    async def extract(self, job: ProcessedJob) -> AIExtraction: ...


class TelegramGateway(Protocol):
    async def send(self, chat_id: int | str, message: TelegramMessage) -> tuple[int, int]: ...


class PipelineRepository(Protocol):
    async def begin_collection(self, source_key: str) -> str: ...
    async def save_raw(self, run_id: str, raw: RawJob) -> tuple[str, bool]: ...
    async def find_duplicate(self, job: ProcessedJob) -> ExistingIdentity | None: ...
    async def record_duplicate(self, raw_id: str, result: DuplicateResult) -> None: ...
    async def mark_raw_status(
        self, raw_id: str, status: str, error_code: str | None = None
    ) -> None: ...
    async def save_job_and_outbox(
        self,
        raw_id: str,
        job: ProcessedJob,
        message: TelegramMessage | None,
        rejection_reasons: list[str],
    ) -> tuple[str, str]: ...
    async def log_event(
        self,
        event: str,
        *,
        source: str,
        entity_id: str | None,
        duration_ms: int | None = None,
        metadata: dict[str, object] | None = None,
        error: str | None = None,
    ) -> None: ...

    async def finish_collection(
        self,
        run_id: str,
        *,
        discovered: int,
        stored: int,
        duplicates: int,
        failed: int,
        error: str | None = None,
    ) -> None: ...


# Avoid importing the Pydantic schema at runtime solely for the protocol annotation.
from job_aggregator.application.ai import AIExtraction  # noqa: E402
