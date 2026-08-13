"""Job data builder utilities."""

from dataclasses import dataclass, field
from typing import Dict, Optional, List
from job_aggregator.enums import JobStatus, JobLevel, EmploymentType, WorkType


@dataclass
class JobDataBuilder:
    """Builder for job data objects."""

    title: str
    company: str
    url: str
    source: str
    status: JobStatus = JobStatus.UNKNOWN
    level: JobLevel = JobLevel.UNKNOWN
    employment_type: EmploymentType = EmploymentType.UNKNOWN
    work_type: WorkType = WorkType.UNKNOWN
    description: Optional[str] = None
    requirements: Optional[str] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    currency: Optional[str] = None
    location: Optional[str] = None
    posted_at: Optional[str] = None
    tags: List[str] = field(default_factory=list)
    metadata: Dict[str, str] = field(default_factory=dict)

    def with_description(self, description: str) -> "JobDataBuilder":
        """Set job description."""
        self.description = description
        return self

    def with_requirements(self, requirements: str) -> "JobDataBuilder":
        """Set job requirements."""
        self.requirements = requirements
        return self

    def with_salary(
        self, salary_min: float, salary_max: float, currency: str = "USD"
    ) -> "JobDataBuilder":
        """Set salary range."""
        self.salary_min = salary_min
        self.salary_max = salary_max
        self.currency = currency
        return self

    def with_location(self, location: str) -> "JobDataBuilder":
        """Set job location."""
        self.location = location
        return self

    def with_level(self, level: JobLevel) -> "JobDataBuilder":
        """Set experience level."""
        self.level = level
        return self

    def with_employment_type(self, employment_type: EmploymentType) -> "JobDataBuilder":
        """Set employment type."""
        self.employment_type = employment_type
        return self

    def with_work_type(self, work_type: WorkType) -> "JobDataBuilder":
        """Set work type."""
        self.work_type = work_type
        return self

    def add_tag(self, tag: str) -> "JobDataBuilder":
        """Add a tag."""
        if tag not in self.tags:
            self.tags.append(tag)
        return self

    def add_tags(self, tags: List[str]) -> "JobDataBuilder":
        """Add multiple tags."""
        self.tags.extend([t for t in tags if t not in self.tags])
        return self

    def add_metadata(self, key: str, value: str) -> "JobDataBuilder":
        """Add metadata."""
        self.metadata[key] = value
        return self

    def build(self) -> Dict:
        """Build job data dictionary."""
        return {
            "title": self.title,
            "company": self.company,
            "url": self.url,
            "source": self.source,
            "status": self.status.value,
            "level": self.level.value,
            "employment_type": self.employment_type.value,
            "work_type": self.work_type.value,
            "description": self.description,
            "requirements": self.requirements,
            "salary_min": self.salary_min,
            "salary_max": self.salary_max,
            "currency": self.currency,
            "location": self.location,
            "posted_at": self.posted_at,
            "tags": self.tags,
            "metadata": self.metadata,
        }
