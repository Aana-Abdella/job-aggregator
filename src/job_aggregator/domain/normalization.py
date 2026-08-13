from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from job_aggregator.domain.models import (
    EmploymentType,
    ExperienceLevel,
    Salary,
    WorkplaceType,
)

TRACKING_PARAMETERS = {"fbclid", "gclid", "ref", "referrer", "source"}
TRACKING_PREFIXES = ("utm_",)
SPACE_RE = re.compile(r"[\t\r\f\v ]+")
MONEY_RE = re.compile(
    r"(?P<currency>USD|EUR|GBP|\$|€|£)?\s*"
    r"(?P<minimum>\d[\d,]*(?:\.\d+)?)\s*(?P<min_k>[kK])?"
    r"(?:\s*(?:-|\u2013|\u2014|to)\s*(?P<currency_max>USD|EUR|GBP|\$|€|£)?\s*"
    r"(?P<maximum>\d[\d,]*(?:\.\d+)?)\s*(?P<max_k>[kK])?)?"
    r"\s*(?P<currency_after>USD|EUR|GBP)?(?:\s*(?:/|per)\s*(?P<period>hour|day|week|month|year))?",
    re.IGNORECASE,
)


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    text = BeautifulSoup(value, "html.parser").get_text("\n")
    text = unicodedata.normalize("NFKC", text).replace("\u00a0", " ")
    lines = [SPACE_RE.sub(" ", line).strip() for line in text.splitlines()]
    result: list[str] = []
    for line in lines:
        if line and (not result or result[-1] != line):
            result.append(line)
    return "\n".join(result)


def display_name(value: str) -> str:
    cleaned = SPACE_RE.sub(" ", unicodedata.normalize("NFKC", value)).strip()
    if cleaned.isupper() or cleaned.islower():
        return cleaned.title()
    return cleaned


def comparison_key(value: str | None) -> str | None:
    if not value:
        return None
    normalized = unicodedata.normalize("NFKD", value).casefold()
    return re.sub(r"[^a-z0-9+#.]+", " ", normalized).strip() or None


def canonicalize_url(value: str) -> str:
    parts = urlsplit(value.strip())
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError("URL must be an absolute HTTP(S) URL")
    query = [
        (key, val)
        for key, val in parse_qsl(parts.query, keep_blank_values=True)
        if key.casefold() not in TRACKING_PARAMETERS
        and not key.casefold().startswith(TRACKING_PREFIXES)
    ]
    path = re.sub(r"/{2,}", "/", parts.path).rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def parse_employment_type(*values: str | None) -> EmploymentType:
    text = " ".join(value or "" for value in values).casefold().replace("-", " ")
    mappings = (
        (EmploymentType.INTERNSHIP, ("internship", "intern")),
        (EmploymentType.FREELANCE, ("freelance",)),
        (EmploymentType.PART_TIME, ("part time",)),
        (EmploymentType.CONTRACT, ("contract", "contractor")),
        (EmploymentType.TEMPORARY, ("temporary",)),
        (EmploymentType.FULL_TIME, ("full time", "permanent")),
    )
    return next(
        (kind for kind, aliases in mappings if any(a in text for a in aliases)),
        EmploymentType.UNKNOWN,
    )


def parse_workplace(location: str | None, description: str) -> tuple[WorkplaceType, str | None]:
    location_text = location or ""
    sample = f"{location_text}\n{description[:1500]}".casefold()
    if re.search(r"\bhybrid\b", sample):
        return WorkplaceType.HYBRID, location_text or None
    if re.search(r"\b(on[ -]?site|in office)\b", sample):
        return WorkplaceType.ONSITE, location_text or None
    if re.search(r"\b(remote|work from anywhere|distributed)\b", sample):
        restriction = location_text or None
        if restriction and comparison_key(restriction) in {
            "remote",
            "remote worldwide",
            "worldwide",
        }:
            restriction = None
        return WorkplaceType.REMOTE, restriction
    return WorkplaceType.UNKNOWN, None


def parse_experience(title: str, description: str) -> ExperienceLevel:
    text = f"{title}\n{description[:2000]}".casefold()
    patterns = (
        (ExperienceLevel.PRINCIPAL, r"\bprincipal\b"),
        (ExperienceLevel.LEAD, r"\b(lead|staff)\b"),
        (ExperienceLevel.SENIOR, r"\b(senior|sr\.?)\b"),
        (ExperienceLevel.JUNIOR, r"\b(junior|jr\.?)\b"),
        (ExperienceLevel.ENTRY, r"\b(entry[ -]level|graduate)\b"),
        (ExperienceLevel.INTERNSHIP, r"\b(intern|internship)\b"),
        (ExperienceLevel.MID, r"\b(mid[ -]level|intermediate)\b"),
    )
    return next(
        (level for level, pattern in patterns if re.search(pattern, text)), ExperienceLevel.UNKNOWN
    )


def parse_salary(value: str | None) -> Salary:
    if not value:
        return Salary()
    match = MONEY_RE.search(value)
    if not match:
        return Salary(original=value)
    symbol = match.group("currency") or match.group("currency_max") or match.group("currency_after")
    currency = {"$": "USD", "€": "EUR", "£": "GBP"}.get(
        symbol or "", (symbol or "").upper() or None
    )
    try:
        minimum = Decimal(match.group("minimum").replace(",", ""))
        maximum = (
            Decimal(match.group("maximum").replace(",", "")) if match.group("maximum") else None
        )
    except InvalidOperation:
        return Salary(original=value)
    if match.group("min_k"):
        minimum *= 1000
    if maximum is not None and match.group("max_k"):
        maximum *= 1000
    return Salary(minimum, maximum, currency, (match.group("period") or "unknown").lower(), value)


def parse_deadline(text: str, *, today: date | None = None) -> date | None:
    today = today or date.today()
    iso = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", text)
    if iso:
        try:
            return date.fromisoformat(iso.group(0))
        except ValueError:
            return None
    dmy = re.search(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b", text)
    if dmy:
        try:
            return date(int(dmy.group(3)), int(dmy.group(2)), int(dmy.group(1)))
        except ValueError:
            return None
    months = "January February March April May June July August September October November December"
    named = re.search(rf"\b({'|'.join(months.split())})\s+(\d{{1,2}}),\s*(20\d{{2}})\b", text, re.I)
    if named:
        return datetime.strptime(named.group(0), "%B %d, %Y").date()
    weekday = re.search(
        r"applications? (?:close|closes|closing) (?:on )?"
        r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b",
        text,
        re.I,
    )
    if weekday:
        target = list(
            ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
        ).index(weekday.group(1).casefold())
        delta = (target - today.weekday()) % 7 or 7
        return today + timedelta(days=delta)
    return None


def stable_hash(value: object) -> str:
    payload = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(payload.encode()).hexdigest()
