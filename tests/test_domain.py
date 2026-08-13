from datetime import UTC, datetime
from decimal import Decimal

from job_aggregator.application.processor import process_raw_job
from job_aggregator.domain.intelligence import SKILLS, classify_category, extract_skills
from job_aggregator.domain.models import DuplicateDecision, RawJob
from job_aggregator.domain.normalization import canonicalize_url, parse_salary
from job_aggregator.domain.policies import ExistingIdentity, detect_duplicate
from job_aggregator.infrastructure.db.repository import CATEGORIES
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


def test_initial_skill_taxonomy_covers_requested_technology_groups() -> None:
    expected = {
        "JavaScript",
        "TypeScript",
        "Python",
        "Java",
        "Go",
        "Rust",
        "PHP",
        "C#",
        "React",
        "Next.js",
        "Vue",
        "Angular",
        "Svelte",
        "Tailwind CSS",
        "Node.js",
        "Express",
        "NestJS",
        "FastAPI",
        "Django",
        "Spring Boot",
        "PostgreSQL",
        "MySQL",
        "MongoDB",
        "Redis",
        "Docker",
        "Kubernetes",
        "AWS",
        "Azure",
        "GCP",
        "GitHub Actions",
        "Terraform",
        "OpenAI",
        "Gemini",
        "Claude",
        "LangChain",
        "LlamaIndex",
        "Ollama",
        "Solidity",
        "Ethereum",
        "EVM",
        "Wagmi",
        "Viem",
        "Foundry",
    }
    assert expected <= {skill.canonical for skill in SKILLS}


def test_initial_category_taxonomy_covers_requested_job_fields() -> None:
    assert {name for _, name in CATEGORIES} == {
        "Frontend Development",
        "Backend Development",
        "Full Stack Development",
        "Mobile Development",
        "DevOps",
        "Cloud",
        "Cybersecurity",
        "Data Science",
        "Machine Learning",
        "AI",
        "Blockchain",
        "Web3",
        "UI/UX",
        "QA/Testing",
        "Product Management",
        "Technical Support",
        "Internship",
        "Freelance",
        "Other",
    }


def test_skill_aliases_and_initial_category_titles_are_classified() -> None:
    matches = extract_skills(
        "Requirements\n- Golang, Nest.js, Google Cloud Platform, Llama Index, EVM, and Viem"
    )
    assert {match.canonical_name for match in matches} == {
        "Go",
        "NestJS",
        "GCP",
        "LlamaIndex",
        "EVM",
        "Viem",
    }
    assert classify_category("Cybersecurity Analyst", [], None) == "cybersecurity"
    assert classify_category("Product Manager", [], None) == "product-management"
    assert classify_category("Technical Support Engineer", [], None) == "technical-support"
