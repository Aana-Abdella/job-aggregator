from __future__ import annotations

from job_aggregator.domain.intelligence import (
    classify_category,
    extract_bullets,
    extract_skills,
    purpose_from_description,
    quality_score,
)
from job_aggregator.domain.models import ProcessedJob, RawJob
from job_aggregator.domain.normalization import (
    canonicalize_url,
    clean_text,
    comparison_key,
    display_name,
    parse_deadline,
    parse_employment_type,
    parse_experience,
    parse_salary,
    parse_workplace,
    stable_hash,
)


class InvalidRawJob(ValueError):
    pass


def process_raw_job(raw: RawJob, *, source_name: str) -> ProcessedJob:
    description = clean_text(raw.description or raw.raw_html)
    title = display_name(clean_text(raw.title)) if raw.title else ""
    company = display_name(clean_text(raw.company)) if raw.company else ""
    if not title or not company or not description:
        missing = [
            name
            for name, value in (
                ("title", title),
                ("company", company),
                ("description", description),
            )
            if not value
        ]
        raise InvalidRawJob(f"missing required raw fields: {', '.join(missing)}")
    canonical_url = canonicalize_url(raw.source_url)
    location = clean_text(raw.location) or None
    workplace, remote_restriction = parse_workplace(location, description)
    employment = parse_employment_type(
        str(raw.source_fields.get("job_type", "")), title, description[:1000]
    )
    salary = parse_salary(str(raw.source_fields.get("salary") or "") or None)
    responsibilities = extract_bullets(
        description, r"responsibilities|what you(?:'|\u2019)ll do|the role"
    )
    requirements = extract_bullets(
        description, r"requirements?|qualifications?|what you(?:'|\u2019)ll bring"
    )
    skills = extract_skills(description)
    category = classify_category(
        title, skills, str(raw.source_fields.get("category") or "") or None
    )
    purpose = purpose_from_description(title, description, responsibilities)
    deadline = parse_deadline(description)
    normalized_title = comparison_key(title)
    normalized_company = comparison_key(company)
    normalized_location = comparison_key(location)
    assert normalized_title and normalized_company
    payload_hash = stable_hash(
        {
            "source": raw.source,
            "external_id": raw.external_id,
            "url": raw.source_url,
            "title": raw.title,
            "company": raw.company,
            "location": raw.location,
            "description": raw.description,
            "posted_at": raw.posted_at,
            "source_fields": raw.source_fields,
        }
    )
    content_hash = stable_hash(
        {
            "company": normalized_company,
            "title": normalized_title,
            "location": normalized_location,
            "description": comparison_key(description),
        }
    )
    score = quality_score(
        title=title,
        company=company,
        description=description,
        source_url=canonical_url,
        location=location,
        salary_available=salary.minimum is not None,
        requirements=requirements,
        posted=raw.posted_at is not None,
    )
    return ProcessedJob(
        source=raw.source,
        source_name=source_name,
        external_id=raw.external_id,
        source_url=raw.source_url,
        canonical_url=canonical_url,
        title=title,
        normalized_title=normalized_title,
        company=company,
        normalized_company=normalized_company,
        location=location,
        normalized_location=normalized_location,
        workplace_type=workplace,
        remote_restriction=remote_restriction,
        employment_type=employment,
        salary=salary,
        experience_level=parse_experience(title, description),
        description=description,
        purpose=purpose,
        responsibilities=responsibilities,
        requirements=requirements,
        skills=skills,
        category_slug=category,
        posted_at=raw.posted_at,
        deadline=deadline,
        content_hash=content_hash,
        quality_score=score,
        discovered_at=raw.discovered_at,
        raw_payload_hash=payload_hash,
    )
