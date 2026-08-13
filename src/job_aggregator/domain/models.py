from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any


class WorkplaceType(StrEnum):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"
    UNKNOWN = "unknown"


class EmploymentType(StrEnum):
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACT = "contract"
    TEMPORARY = "temporary"
    INTERNSHIP = "internship"
    FREELANCE = "freelance"
    UNKNOWN = "unknown"


class ExperienceLevel(StrEnum):
    INTERNSHIP = "internship"
    ENTRY = "entry"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    PRINCIPAL = "principal"
    UNKNOWN = "unknown"


class SkillKind(StrEnum):
    REQUIRED = "required"
    PREFERRED = "preferred"
    MENTIONED = "mentioned"


class DuplicateDecision(StrEnum):
    EXACT = "exact"
    PROBABLE = "probable"
    DISTINCT = "distinct"


@dataclass(frozen=True, slots=True)
class RawJob:
    source: str
    external_id: str | None
    source_url: str
    title: str | None
    company: str | None
    location: str | None
    description: str | None
    posted_at: datetime | None
    raw_html: str | None = None
    source_fields: dict[str, Any] = field(default_factory=dict)
    discovered_at: datetime = field(default_factory=lambda: datetime.now().astimezone())


@dataclass(frozen=True, slots=True)
class Salary:
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    currency: str | None = None
    period: str | None = None
    original: str | None = None


@dataclass(frozen=True, slots=True)
class SkillMatch:
    canonical_name: str
    kind: SkillKind
    evidence: str
    confidence: Decimal = Decimal("1.0")


@dataclass(slots=True)
class ProcessedJob:
    source: str
    source_name: str
    external_id: str | None
    source_url: str
    canonical_url: str
    title: str
    normalized_title: str
    company: str
    normalized_company: str
    location: str | None
    normalized_location: str | None
    workplace_type: WorkplaceType
    remote_restriction: str | None
    employment_type: EmploymentType
    salary: Salary
    experience_level: ExperienceLevel
    description: str
    purpose: str | None
    responsibilities: list[str]
    requirements: list[str]
    skills: list[SkillMatch]
    category_slug: str
    posted_at: datetime | None
    deadline: date | None
    content_hash: str
    quality_score: int
    discovered_at: datetime
    raw_payload_hash: str

    @property
    def required_skills(self) -> list[str]:
        return [s.canonical_name for s in self.skills if s.kind == SkillKind.REQUIRED]

    @property
    def preferred_skills(self) -> list[str]:
        return [s.canonical_name for s in self.skills if s.kind == SkillKind.PREFERRED]


@dataclass(frozen=True, slots=True)
class DuplicateResult:
    decision: DuplicateDecision
    score: Decimal
    signals: tuple[str, ...]
    matched_job_id: str | None = None


@dataclass(frozen=True, slots=True)
class TelegramMessage:
    text: str
    apply_url: str
    parse_mode: str = "HTML"
