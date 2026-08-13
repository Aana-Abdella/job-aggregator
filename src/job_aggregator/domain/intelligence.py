from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from job_aggregator.domain.models import SkillKind, SkillMatch


@dataclass(frozen=True, slots=True)
class SkillDefinition:
    canonical: str
    aliases: tuple[str, ...]
    categories: tuple[str, ...]


# The persistence bootstrap mirrors this catalog into PostgreSQL. Keeping deterministic
# extraction here makes processing useful before admin-managed taxonomy is enabled.
SKILLS = (
    SkillDefinition(
        "JavaScript", ("javascript",), ("frontend-development", "full-stack-development")
    ),
    SkillDefinition(
        "TypeScript", ("typescript",), ("frontend-development", "full-stack-development")
    ),
    SkillDefinition(
        "Python", ("python",), ("backend-development", "data-science", "machine-learning")
    ),
    SkillDefinition("Java", ("java",), ("backend-development",)),
    SkillDefinition("Go", ("golang", "go"), ("backend-development",)),
    SkillDefinition("Rust", ("rust",), ("backend-development",)),
    SkillDefinition("PHP", ("php",), ("backend-development",)),
    SkillDefinition("C#", ("c#", "c sharp"), ("backend-development",)),
    SkillDefinition(
        "React", ("react", "react.js", "reactjs", "react js"), ("frontend-development",)
    ),
    SkillDefinition("Next.js", ("next.js", "nextjs", "next js"), ("frontend-development",)),
    SkillDefinition("Vue", ("vue", "vue.js", "vuejs"), ("frontend-development",)),
    SkillDefinition("Angular", ("angular",), ("frontend-development",)),
    SkillDefinition("Svelte", ("svelte",), ("frontend-development",)),
    SkillDefinition("Tailwind CSS", ("tailwind", "tailwind css"), ("frontend-development",)),
    SkillDefinition("Node.js", ("node.js", "nodejs", "node js"), ("backend-development",)),
    SkillDefinition("Express", ("express", "express.js", "expressjs"), ("backend-development",)),
    SkillDefinition("NestJS", ("nestjs", "nest.js", "nest js"), ("backend-development",)),
    SkillDefinition("Django", ("django",), ("backend-development",)),
    SkillDefinition("FastAPI", ("fastapi",), ("backend-development",)),
    SkillDefinition("Spring Boot", ("spring boot", "springboot"), ("backend-development",)),
    SkillDefinition("PostgreSQL", ("postgresql", "postgres"), ("backend-development",)),
    SkillDefinition("MySQL", ("mysql",), ("backend-development",)),
    SkillDefinition("MongoDB", ("mongodb",), ("backend-development",)),
    SkillDefinition("Redis", ("redis",), ("backend-development", "devops")),
    SkillDefinition("Docker", ("docker",), ("devops",)),
    SkillDefinition("Kubernetes", ("kubernetes", "k8s"), ("devops", "cloud")),
    SkillDefinition("AWS", ("aws", "amazon web services"), ("cloud", "devops")),
    SkillDefinition("Azure", ("azure", "microsoft azure"), ("cloud", "devops")),
    SkillDefinition("GCP", ("gcp", "google cloud platform"), ("cloud", "devops")),
    SkillDefinition("GitHub Actions", ("github actions",), ("devops",)),
    SkillDefinition("Terraform", ("terraform",), ("devops", "cloud")),
    SkillDefinition("Git", ("git",), ()),
    SkillDefinition(
        "REST APIs", ("rest api", "restful api", "rest apis"), ("backend-development",)
    ),
    SkillDefinition("TensorFlow", ("tensorflow",), ("machine-learning",)),
    SkillDefinition("OpenAI", ("openai",), ("ai",)),
    SkillDefinition("Gemini", ("gemini", "google gemini"), ("ai",)),
    SkillDefinition("Claude", ("claude", "anthropic claude"), ("ai",)),
    SkillDefinition("LangChain", ("langchain",), ("ai",)),
    SkillDefinition("LlamaIndex", ("llamaindex", "llama index"), ("ai",)),
    SkillDefinition("Ollama", ("ollama",), ("ai",)),
    SkillDefinition("Solidity", ("solidity",), ("blockchain", "web3")),
    SkillDefinition("Ethereum", ("ethereum",), ("blockchain", "web3")),
    SkillDefinition("EVM", ("evm", "ethereum virtual machine"), ("blockchain", "web3")),
    SkillDefinition("Wagmi", ("wagmi",), ("web3",)),
    SkillDefinition("Viem", ("viem",), ("web3",)),
    SkillDefinition("Foundry", ("foundry",), ("blockchain", "web3")),
)

PREFERRED_HEADINGS = re.compile(r"\b(nice to have|preferred|bonus|desirable|a plus)\b", re.I)
REQUIRED_HEADINGS = re.compile(r"\b(requirements?|required|must have|qualifications?)\b", re.I)


def _contains_alias(text: str, alias: str) -> bool:
    return bool(re.search(rf"(?<![\w]){re.escape(alias)}(?![\w])", text, re.I))


def extract_skills(description: str) -> list[SkillMatch]:
    sections: list[tuple[SkillKind, str]] = []
    current = SkillKind.MENTIONED
    buffer: list[str] = []
    for line in description.splitlines():
        if PREFERRED_HEADINGS.search(line):
            sections.append((current, "\n".join(buffer)))
            current, buffer = SkillKind.PREFERRED, []
        elif REQUIRED_HEADINGS.search(line):
            sections.append((current, "\n".join(buffer)))
            current, buffer = SkillKind.REQUIRED, []
        else:
            buffer.append(line)
    sections.append((current, "\n".join(buffer)))

    found: dict[str, SkillMatch] = {}
    priority = {SkillKind.MENTIONED: 0, SkillKind.PREFERRED: 1, SkillKind.REQUIRED: 2}
    for kind, text in sections:
        for skill in SKILLS:
            alias = next((a for a in skill.aliases if _contains_alias(text, a)), None)
            if alias and (
                skill.canonical not in found
                or priority[kind] > priority[found[skill.canonical].kind]
            ):
                found[skill.canonical] = SkillMatch(skill.canonical, kind, alias, Decimal("0.95"))
    return sorted(found.values(), key=lambda item: (item.kind.value, item.canonical_name))


def classify_category(title: str, skills: list[SkillMatch], source_category: str | None) -> str:
    text = f"{title} {source_category or ''}".casefold()
    explicit = (
        ("internship", ("intern",)),
        ("full-stack-development", ("full stack", "full-stack", "fullstack")),
        ("frontend-development", ("frontend", "front-end", "front end")),
        ("backend-development", ("backend", "back-end", "back end")),
        ("cybersecurity", ("cybersecurity", "cyber security", "infosec")),
        ("product-management", ("product manager", "product management", "product owner")),
        ("technical-support", ("technical support", "support engineer", "help desk", "helpdesk")),
        ("freelance", ("freelance", "freelancer")),
        ("web3", ("web3",)),
        ("blockchain", ("blockchain", "solidity")),
        ("ai", ("artificial intelligence", "ai engineer", "generative ai", "llm engineer")),
        ("machine-learning", ("machine learning", "ml engineer")),
        ("data-science", ("data scientist", "data science")),
        ("devops", ("devops", "site reliability", "sre")),
        ("cloud", ("cloud engineer", "cloud architect")),
        ("mobile-development", ("mobile", "android", "ios")),
        ("ui-ux", ("ui/ux", "ux designer", "product designer")),
        ("qa-testing", ("quality assurance", "qa engineer", "test engineer")),
    )
    for category, aliases in explicit:
        if any(alias in text for alias in aliases):
            return category
    categories = {
        category
        for match in skills
        for skill in SKILLS
        if skill.canonical == match.canonical_name
        for category in skill.categories
    }
    if "frontend-development" in categories and "backend-development" in categories:
        return "full-stack-development"
    for category in (
        "frontend-development",
        "backend-development",
        "devops",
        "cloud",
        "ai",
        "machine-learning",
        "data-science",
        "web3",
        "blockchain",
    ):
        if category in categories:
            return category
    return "other"


def extract_bullets(description: str, heading: str) -> list[str]:
    heading_re = re.compile(heading, re.I)
    stop_re = re.compile(
        r"^(requirements?|qualifications?|responsibilities|nice to have|benefits|about)", re.I
    )
    active = False
    result: list[str] = []
    for line in description.splitlines():
        stripped = line.strip(" •-*\t")
        if heading_re.search(stripped):
            active = True
            continue
        if active and stop_re.match(stripped):
            break
        if (
            active
            and 8 <= len(stripped) <= 240
            and stripped.casefold() not in {item.casefold() for item in result}
        ):
            result.append(stripped.rstrip("."))
    return result[:8]


def purpose_from_description(
    title: str, description: str, responsibilities: list[str]
) -> str | None:
    if responsibilities:
        action = responsibilities[0][0].lower() + responsibilities[0][1:]
        return f"The company is looking for a {title} to {action.rstrip('.')}."
    sentences = re.split(r"(?<=[.!?])\s+", description.replace("\n", " "))
    candidate = next(
        (s.strip() for s in sentences if title.casefold() in s.casefold() and 30 <= len(s) <= 280),
        None,
    )
    return candidate


def quality_score(
    *,
    title: str,
    company: str,
    description: str,
    source_url: str,
    location: str | None,
    salary_available: bool,
    requirements: list[str],
    posted: bool,
) -> int:
    score = 0
    score += 12 if title else 0
    score += 12 if company else 0
    score += 20 if len(description) >= 300 else 8 if description else 0
    score += 15 if source_url.startswith("https://") else 5
    score += 10 if location else 0
    score += 10 if requirements else 0
    score += 8 if salary_available else 0
    score += 8 if posted else 0
    score += 5 if len(description) <= 20_000 else 0
    return min(score, 100)
