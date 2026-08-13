from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Protocol

from job_aggregator.domain.models import EmploymentType, ExperienceLevel, WorkplaceType


@dataclass(frozen=True, slots=True)
class JobSearchQuery:
    text: str | None = None
    categories: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    experience_levels: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    workplace_types: tuple[str, ...] = ()
    employment_types: tuple[str, ...] = ()
    entry_level_only: bool = False
    offset: int = 0
    limit: int = 5


@dataclass(frozen=True, slots=True)
class JobView:
    id: str
    title: str
    company: str
    category_slug: str
    category_name: str
    location: str | None
    workplace_type: str
    remote_restriction: str | None
    employment_type: str
    experience_level: str
    salary_min: Decimal | None
    salary_max: Decimal | None
    salary_currency: str | None
    salary_period: str | None
    purpose: str | None
    description: str
    responsibilities: tuple[str, ...]
    requirements: tuple[str, ...]
    required_skills: tuple[str, ...]
    preferred_skills: tuple[str, ...]
    source_name: str
    apply_url: str
    posted_at: datetime | None
    discovered_at: datetime
    deadline: date | None
    quality_score: int
    saved: bool = False


@dataclass(frozen=True, slots=True)
class AlertDelivery:
    notification_id: str
    alert_id: str
    telegram_user_id: int
    job: JobView
    timezone: str
    quiet_hours_start: time | None
    quiet_hours_end: time | None
    last_notified_at: datetime | None
    minimum_interval_minutes: int
    attempt_count: int


@dataclass(frozen=True, slots=True)
class SearchPage:
    items: tuple[JobView, ...]
    total: int
    offset: int
    limit: int

    @property
    def has_previous(self) -> bool:
        return self.offset > 0

    @property
    def has_next(self) -> bool:
        return self.offset + len(self.items) < self.total


@dataclass(frozen=True, slots=True)
class UserProfile:
    telegram_user_id: int
    username: str | None = None
    language_code: str = "en"
    timezone: str = "UTC"
    role_title: str | None = None
    experience_level: str = ExperienceLevel.UNKNOWN.value
    remote_only: bool = False
    locations: tuple[str, ...] = ()
    employment_types: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    salary_min: Decimal | None = None
    salary_currency: str | None = None
    notifications_enabled: bool = True
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None


@dataclass(frozen=True, slots=True)
class JobAlert:
    id: str
    name: str
    filters: JobSearchQuery
    frequency: str
    enabled: bool
    minimum_match_score: int = 60


@dataclass(frozen=True, slots=True)
class MatchConfiguration:
    weights: dict[str, int]
    thresholds: dict[str, int]

    def __post_init__(self) -> None:
        if sum(self.weights.values()) != 100:
            raise ValueError("match weights must total 100")


@dataclass(frozen=True, slots=True)
class MatchResult:
    score: int
    label: str
    matched: tuple[str, ...]
    missing: tuple[str, ...]
    contributions: dict[str, int] = field(default_factory=dict)


class JobDiscoveryRepository(Protocol):
    async def upsert_user(
        self, telegram_user_id: int, username: str | None, language_code: str
    ) -> UserProfile: ...

    async def get_profile(self, telegram_user_id: int) -> UserProfile | None: ...
    async def update_profile(self, profile: UserProfile) -> UserProfile: ...
    async def delete_user_data(self, telegram_user_id: int) -> bool: ...
    async def search_jobs(
        self, query: JobSearchQuery, user_id: int | None = None
    ) -> SearchPage: ...
    async def get_job(self, job_id: str, user_id: int | None = None) -> JobView | None: ...
    async def save_job(self, telegram_user_id: int, job_id: str) -> bool: ...
    async def remove_saved_job(self, telegram_user_id: int, job_id: str) -> bool: ...
    async def saved_jobs(self, telegram_user_id: int, offset: int, limit: int) -> SearchPage: ...
    async def create_alert(
        self,
        telegram_user_id: int,
        name: str,
        query: JobSearchQuery,
        frequency: str,
        minimum_match_score: int,
    ) -> JobAlert: ...
    async def list_alerts(self, telegram_user_id: int) -> tuple[JobAlert, ...]: ...
    async def remove_alert(self, telegram_user_id: int, alert_id: str) -> bool: ...
    async def system_statistics(self) -> dict[str, int]: ...

    async def materialize_alert_deliveries(self, *, now: datetime, limit: int) -> int: ...

    async def claim_alert_deliveries(
        self,
        *,
        worker_id: str,
        limit: int,
        lease_seconds: int,
        minimum_interval_minutes: int,
        now: datetime,
    ) -> tuple[AlertDelivery, ...]: ...

    async def defer_alert_delivery(
        self,
        notification_id: str,
        *,
        worker_id: str,
        next_attempt_at: datetime,
        reason: str,
    ) -> None: ...

    async def complete_alert_delivery(
        self,
        notification_id: str,
        *,
        worker_id: str,
        telegram_message_id: int,
        delivered_at: datetime,
    ) -> None: ...

    async def fail_alert_delivery(
        self,
        notification_id: str,
        *,
        worker_id: str,
        next_attempt_at: datetime,
        error: str,
        terminal: bool,
    ) -> None: ...


EXPERIENCE_TERMS = {
    "intern": ExperienceLevel.INTERNSHIP.value,
    "internship": ExperienceLevel.INTERNSHIP.value,
    "entry": ExperienceLevel.ENTRY.value,
    "entry-level": ExperienceLevel.ENTRY.value,
    "graduate": ExperienceLevel.ENTRY.value,
    "junior": ExperienceLevel.JUNIOR.value,
    "mid": ExperienceLevel.MID.value,
    "mid-level": ExperienceLevel.MID.value,
    "senior": ExperienceLevel.SENIOR.value,
    "lead": ExperienceLevel.LEAD.value,
}

CATEGORY_TERMS = {
    "frontend": "frontend-development",
    "backend": "backend-development",
    "fullstack": "full-stack-development",
    "full-stack": "full-stack-development",
    "mobile": "mobile-development",
    "devops": "devops",
    "cloud": "cloud",
    "security": "cybersecurity",
    "cybersecurity": "cybersecurity",
    "data": "data-science",
    "machine-learning": "machine-learning",
    "ml": "machine-learning",
    "ai": "ai",
    "web3": "web3",
    "blockchain": "blockchain",
    "design": "ui-ux",
    "qa": "qa-testing",
    "testing": "qa-testing",
}

EMPLOYMENT_TERMS = {
    "full-time": EmploymentType.FULL_TIME.value,
    "part-time": EmploymentType.PART_TIME.value,
    "contract": EmploymentType.CONTRACT.value,
    "freelance": EmploymentType.FREELANCE.value,
    "internship": EmploymentType.INTERNSHIP.value,
}

KNOWN_SKILLS = {
    "react": "React",
    "next.js": "Next.js",
    "nextjs": "Next.js",
    "typescript": "TypeScript",
    "javascript": "JavaScript",
    "python": "Python",
    "java": "Java",
    "node.js": "Node.js",
    "nodejs": "Node.js",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "aws": "AWS",
    "azure": "Azure",
    "gcp": "GCP",
    "solidity": "Solidity",
    "postgresql": "PostgreSQL",
}


def parse_search_query(text: str, *, limit: int = 5) -> JobSearchQuery:
    normalized = " ".join(text.casefold().split())
    tokens = set(normalized.replace(",", " ").split())
    categories = {value for term, value in CATEGORY_TERMS.items() if term in tokens}
    experiences = {value for term, value in EXPERIENCE_TERMS.items() if term in tokens}
    employment = {value for term, value in EMPLOYMENT_TERMS.items() if term in tokens}
    skills = {value for term, value in KNOWN_SKILLS.items() if term in tokens}
    workplaces: set[str] = set()
    if "remote" in tokens:
        workplaces.add(WorkplaceType.REMOTE.value)
    elif "hybrid" in tokens:
        workplaces.add(WorkplaceType.HYBRID.value)
    elif "onsite" in tokens or "on-site" in tokens:
        workplaces.add(WorkplaceType.ONSITE.value)
    recognized = set(CATEGORY_TERMS) | set(EXPERIENCE_TERMS) | set(EMPLOYMENT_TERMS)
    recognized |= set(KNOWN_SKILLS) | {"jobs", "job", "remote", "hybrid", "onsite", "on-site"}
    remaining = " ".join(token for token in normalized.split() if token not in recognized).strip()
    return JobSearchQuery(
        text=remaining or None,
        categories=tuple(sorted(categories)),
        skills=tuple(sorted(skills)),
        experience_levels=tuple(sorted(experiences)),
        workplace_types=tuple(sorted(workplaces)),
        employment_types=tuple(sorted(employment)),
        entry_level_only=bool(experiences & {"internship", "entry", "junior"}),
        limit=limit,
    )


def query_from_profile(profile: UserProfile, *, limit: int = 5) -> JobSearchQuery:
    return JobSearchQuery(
        text=profile.role_title,
        categories=profile.categories,
        skills=profile.skills,
        experience_levels=(profile.experience_level,)
        if profile.experience_level != ExperienceLevel.UNKNOWN.value
        else (),
        locations=profile.locations,
        workplace_types=(WorkplaceType.REMOTE.value,) if profile.remote_only else (),
        employment_types=profile.employment_types,
        limit=limit,
    )


def calculate_match(
    job: JobView, profile: UserProfile, configuration: MatchConfiguration
) -> MatchResult:
    weights = configuration.weights
    contributions: dict[str, int] = {}
    matched: list[str] = []
    missing: list[str] = []

    wanted_skills = {skill.casefold(): skill for skill in profile.skills}
    job_skills = {skill.casefold() for skill in job.required_skills + job.preferred_skills}
    if wanted_skills:
        skill_hits = sorted(
            original for key, original in wanted_skills.items() if key in job_skills
        )
        ratio = len(skill_hits) / len(wanted_skills)
        contributions["skills"] = round(weights["skills"] * ratio)
        matched.extend(skill_hits)
        missing.extend(
            sorted(original for key, original in wanted_skills.items() if key not in job_skills)
        )
    else:
        contributions["skills"] = 0

    role_hit = bool(
        (profile.role_title and profile.role_title.casefold() in job.title.casefold())
        or job.category_slug in profile.categories
    )
    contributions["role"] = weights["role"] if role_hit else 0
    if role_hit:
        matched.append(job.category_name)

    experience_hit = profile.experience_level in {
        ExperienceLevel.UNKNOWN.value,
        job.experience_level,
    }
    contributions["experience"] = weights["experience"] if experience_hit else 0
    if experience_hit and profile.experience_level != ExperienceLevel.UNKNOWN.value:
        matched.append(f"{profile.experience_level.title()} level")

    location_hit = not profile.locations or any(
        location.casefold() in (job.location or "").casefold() for location in profile.locations
    )
    if profile.remote_only:
        location_hit = job.workplace_type == WorkplaceType.REMOTE.value
    contributions["location"] = weights["location"] if location_hit else 0
    if location_hit and (profile.locations or profile.remote_only):
        matched.append("Remote" if profile.remote_only else "Preferred location")

    employment_hit = not profile.employment_types or job.employment_type in profile.employment_types
    contributions["employment_type"] = weights["employment_type"] if employment_hit else 0
    if employment_hit and profile.employment_types:
        matched.append(job.employment_type.replace("_", " ").title())

    age_days = max(0, (datetime.now(UTC) - (job.posted_at or job.discovered_at)).days)
    contributions["freshness"] = round(weights["freshness"] * max(0, 1 - age_days / 30))
    salary_hit = profile.salary_min is None or (
        job.salary_max is not None and job.salary_max >= profile.salary_min
    )
    contributions["other"] = weights["other"] if salary_hit else 0

    score = min(100, sum(contributions.values()))
    thresholds = configuration.thresholds
    if score >= thresholds["excellent"]:
        label = "Excellent Match"
    elif score >= thresholds["good"]:
        label = "Good Match"
    elif score >= thresholds["possible"]:
        label = "Possible Match"
    else:
        label = "Low Match"
    return MatchResult(score, label, tuple(dict.fromkeys(matched)), tuple(missing), contributions)


class JobDiscoveryService:
    def __init__(
        self,
        repository: JobDiscoveryRepository,
        match_configuration: MatchConfiguration,
        *,
        page_size: int = 5,
    ) -> None:
        self._repository = repository
        self._match_configuration = match_configuration
        self._page_size = page_size

    async def register_user(
        self, telegram_user_id: int, username: str | None, language_code: str | None
    ) -> UserProfile:
        return await self._repository.upsert_user(telegram_user_id, username, language_code or "en")

    async def latest(self, *, offset: int = 0) -> SearchPage:
        return await self._repository.search_jobs(
            JobSearchQuery(offset=max(0, offset), limit=self._page_size)
        )

    async def search(self, text: str, *, offset: int = 0) -> tuple[JobSearchQuery, SearchPage]:
        query = replace(parse_search_query(text, limit=self._page_size), offset=max(0, offset))
        return query, await self._repository.search_jobs(query)

    async def filtered(self, query: JobSearchQuery, *, offset: int = 0) -> SearchPage:
        return await self._repository.search_jobs(
            replace(query, offset=max(0, offset), limit=max(1, min(query.limit, 20)))
        )

    async def job(self, job_id: str, user_id: int | None = None) -> JobView | None:
        return await self._repository.get_job(job_id, user_id)

    async def similar(self, job_id: str, *, offset: int = 0) -> SearchPage:
        job = await self._repository.get_job(job_id)
        if job is None:
            return SearchPage((), 0, 0, self._page_size)
        query = JobSearchQuery(
            categories=(job.category_slug,),
            skills=job.required_skills[:4],
            experience_levels=(job.experience_level,)
            if job.experience_level != ExperienceLevel.UNKNOWN.value
            else (),
            workplace_types=(job.workplace_type,)
            if job.workplace_type != WorkplaceType.UNKNOWN.value
            else (),
            employment_types=(job.employment_type,)
            if job.employment_type != EmploymentType.UNKNOWN.value
            else (),
            offset=offset,
            limit=self._page_size + 1,
        )
        page = await self._repository.search_jobs(query)
        items = tuple(item for item in page.items if item.id != job_id)[: self._page_size]
        return SearchPage(items, max(0, page.total - 1), offset, self._page_size)

    async def recommendations(
        self, telegram_user_id: int, *, offset: int = 0
    ) -> tuple[SearchPage, dict[str, MatchResult]]:
        profile = await self._repository.get_profile(telegram_user_id)
        if profile is None:
            return SearchPage((), 0, 0, self._page_size), {}
        query = replace(query_from_profile(profile, limit=self._page_size), offset=offset)
        page = await self._repository.search_jobs(query, telegram_user_id)
        matches = {
            job.id: calculate_match(job, profile, self._match_configuration) for job in page.items
        }
        ordered = tuple(sorted(page.items, key=lambda item: matches[item.id].score, reverse=True))
        return replace(page, items=ordered), matches

    async def save(self, telegram_user_id: int, job_id: str) -> bool:
        return await self._repository.save_job(telegram_user_id, job_id)

    async def unsave(self, telegram_user_id: int, job_id: str) -> bool:
        return await self._repository.remove_saved_job(telegram_user_id, job_id)

    async def saved(self, telegram_user_id: int, *, offset: int = 0) -> SearchPage:
        return await self._repository.saved_jobs(telegram_user_id, offset, self._page_size)

    async def profile(self, telegram_user_id: int) -> UserProfile | None:
        return await self._repository.get_profile(telegram_user_id)

    async def update_profile(self, profile: UserProfile) -> UserProfile:
        return await self._repository.update_profile(profile)

    async def delete_profile(self, telegram_user_id: int) -> bool:
        return await self._repository.delete_user_data(telegram_user_id)

    async def create_alert(
        self,
        telegram_user_id: int,
        name: str,
        query: JobSearchQuery,
        frequency: str,
        minimum_match_score: int = 60,
    ) -> JobAlert:
        return await self._repository.create_alert(
            telegram_user_id,
            name[:120],
            query,
            frequency,
            max(0, min(100, minimum_match_score)),
        )

    async def alerts(self, telegram_user_id: int) -> tuple[JobAlert, ...]:
        return await self._repository.list_alerts(telegram_user_id)

    async def remove_alert(self, telegram_user_id: int, alert_id: str) -> bool:
        return await self._repository.remove_alert(telegram_user_id, alert_id)

    async def statistics(self) -> dict[str, int]:
        return await self._repository.system_statistics()
