from datetime import UTC, datetime
from decimal import Decimal

from job_aggregator.application.processor import process_raw_job
from job_aggregator.domain.models import DuplicateDecision, RawJob
from job_aggregator.domain.normalization import canonicalize_url, parse_salary
from job_aggregator.domain.policies import ExistingIdentity, detect_duplicate
from job_aggregator.infrastructure.telegram import format_job


def raw_job() -> RawJob:
    return RawJob(
        source="remotive",
        external_id="42",
        source_url="https://remotive.com/remote-jobs/software-dev/example?utm_source=x",
        title="Frontend Developer",
        company="Example Co",
        location="Remote - Europe",
        description="""About the role
We need a Frontend Developer to build accessible web applications.
Requirements
- Strong TypeScript and React experience
- Build responsive interfaces with REST APIs
Nice to have
- Docker knowledge
Responsibilities
- Build and maintain our customer application
- Collaborate with backend engineers
""",
        posted_at=datetime.now(UTC),
        source_fields={"job_type": "full_time", "salary": "$1,500-$2,500/month"},
    )


def test_processing_is_evidence_based_and_formats_apply_button_payload() -> None:
    job = process_raw_job(raw_job(), source_name="Remotive")
    assert job.category_slug == "frontend-development"
    assert "React" in job.required_skills
    assert job.salary.minimum == Decimal("1500")
    assert job.salary.maximum == Decimal("2500")
    assert job.remote_restriction == "Remote - Europe"
    message = format_job(job)
    assert "FRONTEND DEVELOPER" in message.text
    assert "Source: <b>Remotive</b>" in message.text
    assert message.apply_url == "https://remotive.com/remote-jobs/software-dev/example"
    assert len(message.text) <= 4096


def test_canonical_url_removes_tracking_not_real_query_values() -> None:
    value = canonicalize_url("HTTPS://EXAMPLE.COM/jobs/1/?utm_source=x&role=dev#apply")
    assert value == "https://example.com/jobs/1?role=dev"


def test_salary_without_currency_does_not_invent_one() -> None:
    salary = parse_salary("1500-2500 per month")
    assert salary.currency is None


def test_probable_duplicate_is_not_exact() -> None:
    job = process_raw_job(raw_job(), source_name="Remotive")
    existing = ExistingIdentity(
        "d27bd2f9-bf98-47e2-acb4-7a01ae0c3dc2",
        "other",
        None,
        "https://other.example/job",
        "different",
        job.normalized_company,
        job.normalized_title,
        job.normalized_location,
    )
    result = detect_duplicate(job, existing)
    assert result.decision == DuplicateDecision.PROBABLE
