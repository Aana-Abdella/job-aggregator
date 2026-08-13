from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from job_aggregator.domain.models import (
    DuplicateDecision,
    DuplicateResult,
    ExperienceLevel,
    ProcessedJob,
    WorkplaceType,
)


@dataclass(frozen=True, slots=True)
class ExistingIdentity:
    job_id: str
    source: str
    external_id: str | None
    canonical_url: str
    content_hash: str
    normalized_company: str
    normalized_title: str
    normalized_location: str | None


def detect_duplicate(candidate: ProcessedJob, existing: ExistingIdentity) -> DuplicateResult:
    if (
        candidate.source == existing.source
        and candidate.external_id
        and candidate.external_id == existing.external_id
    ):
        return DuplicateResult(
            DuplicateDecision.EXACT, Decimal("1"), ("source_external_id",), existing.job_id
        )
    if candidate.canonical_url == existing.canonical_url:
        return DuplicateResult(
            DuplicateDecision.EXACT, Decimal("1"), ("canonical_url",), existing.job_id
        )
    if candidate.content_hash == existing.content_hash:
        return DuplicateResult(
            DuplicateDecision.EXACT, Decimal("1"), ("content_hash",), existing.job_id
        )
    signals = []
    if candidate.normalized_company == existing.normalized_company:
        signals.append("company")
    if candidate.normalized_title == existing.normalized_title:
        signals.append("title")
    if candidate.normalized_location == existing.normalized_location:
        signals.append("location")
    score = Decimal(len(signals)) / Decimal(3)
    decision = DuplicateDecision.PROBABLE if len(signals) == 3 else DuplicateDecision.DISTINCT
    return DuplicateResult(decision, score, tuple(signals), existing.job_id if signals else None)


@dataclass(frozen=True, slots=True)
class PostingRules:
    minimum_quality_score: int = 55
    allowed_categories: frozenset[str] = field(default_factory=frozenset)
    blocked_categories: frozenset[str] = field(default_factory=frozenset)
    minimum_experience: ExperienceLevel | None = None
    allowed_locations: frozenset[str] = field(default_factory=frozenset)
    remote_only: bool = False
    required_skills: frozenset[str] = field(default_factory=frozenset)
    blocked_companies: frozenset[str] = field(default_factory=frozenset)
    blocked_keywords: frozenset[str] = field(default_factory=frozenset)

    def rejection_reasons(self, job: ProcessedJob) -> list[str]:
        reasons: list[str] = []
        if job.quality_score < self.minimum_quality_score:
            reasons.append("quality_below_minimum")
        if self.allowed_categories and job.category_slug not in self.allowed_categories:
            reasons.append("category_not_allowed")
        if job.category_slug in self.blocked_categories:
            reasons.append("category_blocked")
        if self.remote_only and job.workplace_type != WorkplaceType.REMOTE:
            reasons.append("not_remote")
        if self.allowed_locations and not any(
            value in (job.normalized_location or "") for value in self.allowed_locations
        ):
            reasons.append("location_not_allowed")
        if job.normalized_company in self.blocked_companies:
            reasons.append("company_blocked")
        skill_names = {value.casefold() for value in job.required_skills}
        if self.required_skills and not {s.casefold() for s in self.required_skills}.issubset(
            skill_names
        ):
            reasons.append("required_skills_missing")
        searchable = f"{job.title}\n{job.description}".casefold()
        if any(word.casefold() in searchable for word in self.blocked_keywords):
            reasons.append("blocked_keyword")
        return reasons
