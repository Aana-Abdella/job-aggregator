from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter

from job_aggregator.application.ports import JobReference, SourceHealth
from job_aggregator.domain.models import RawJob


class RemotiveJob(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: int
    url: HttpUrl
    title: str
    company_name: str
    candidate_required_location: str | None = None
    description: str
    publication_date: datetime | None = None
    category: str | None = None
    job_type: str | None = None
    salary: str | None = None


class RemotiveResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    jobs: list[RemotiveJob] = Field(default_factory=list)


class RemotiveSource:
    """Verified public API adapter. Attribution and original links are mandatory."""

    key = "remotive"
    name = "Remotive"
    terms_url = "https://remotive.com/remote-jobs/api"
    attribution_required = True

    def __init__(self, api_url: str, *, timeout: float = 20) -> None:
        self._api_url = api_url
        self._timeout = timeout
        self._cached_payload: dict[str, Any] | None = None

    async def _get_payload(self) -> dict[str, Any]:
        if self._cached_payload is not None:
            return self._cached_payload
        headers = {"User-Agent": "PersonalJobAggregator/0.1 (+local portfolio project)"}
        async with httpx.AsyncClient(
            timeout=self._timeout, headers=headers, follow_redirects=True
        ) as client:
            response = await client.get(self._api_url)
            response.raise_for_status()
            self._cached_payload = TypeAdapter(dict[str, Any]).validate_python(response.json())
            return self._cached_payload

    async def discover_jobs(
        self, cursor: dict[str, object] | None = None
    ) -> AsyncIterator[JobReference]:
        payload = RemotiveResponse.model_validate(await self._get_payload())
        since_value = cursor.get("publication_date") if cursor else None
        since = datetime.fromisoformat(str(since_value)) if since_value else None
        for job in sorted(
            payload.jobs,
            key=lambda value: value.publication_date.timestamp() if value.publication_date else 0,
            reverse=True,
        ):
            posted = job.publication_date
            if since and posted and posted <= since:
                continue
            yield JobReference(external_id=str(job.id), payload=job.model_dump(mode="json"))

    async def fetch_job(self, reference: JobReference) -> RawJob:
        job = RemotiveJob.model_validate(reference.payload)
        posted = job.publication_date
        if posted and posted.tzinfo is None:
            posted = posted.replace(tzinfo=UTC)
        return RawJob(
            source=self.key,
            external_id=str(job.id),
            source_url=str(job.url),
            title=job.title,
            company=job.company_name,
            location=job.candidate_required_location,
            description=job.description,
            posted_at=posted,
            source_fields={
                "category": job.category,
                "job_type": job.job_type,
                "salary": job.salary,
                "attribution": self.name,
            },
        )

    def normalize_job(self, raw_job: RawJob) -> RawJob:
        return raw_job

    def validate(self, raw_job: RawJob) -> list[str]:
        errors = []
        if not raw_job.external_id:
            errors.append("external_id_missing")
        if not raw_job.title:
            errors.append("title_missing")
        if not raw_job.company:
            errors.append("company_missing")
        if not raw_job.description:
            errors.append("description_missing")
        if "remotive.com/remote-jobs/" not in raw_job.source_url:
            errors.append("original_remotive_url_missing")
        return errors

    async def health_check(self) -> SourceHealth:
        checked = datetime.now(UTC)
        try:
            payload = RemotiveResponse.model_validate(await self._get_payload())
            return SourceHealth(bool(payload.jobs), checked, f"{len(payload.jobs)} jobs available")
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            return SourceHealth(False, checked, type(exc).__name__)
