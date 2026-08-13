from __future__ import annotations

import base64
import hashlib
import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from job_aggregator.application.discovery import JobView, MatchResult, SearchPage

MAX_CALLBACK_DATA: Final = 64
MAX_JOB_TEXT: Final = 3900


@dataclass(frozen=True, slots=True)
class CallbackPayload:
    kind: str
    action: str
    value: str

    def encode(self) -> str:
        encoded = f"{self.kind}:{self.action}:{self.value}"
        if len(encoded.encode()) > MAX_CALLBACK_DATA:
            raise ValueError("callback payload is too large")
        return encoded

    @classmethod
    def decode(cls, value: str) -> CallbackPayload | None:
        parts = value.split(":", 2)
        if len(parts) != 3 or any(not part or len(part) > 50 for part in parts):
            return None
        if parts[0] not in {"job", "page", "profile", "alert", "admin"}:
            return None
        return cls(*parts)


def callback(kind: str, action: str, value: str) -> str:
    return CallbackPayload(kind, action, value).encode()


def _money(value: Decimal) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _short(value: str, limit: int) -> str:
    value = " ".join(value.split())
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def _label(value: str | None, fallback: str = "Not specified") -> str:
    if not value or value == "unknown":
        return fallback
    return value.replace("_", " ").title()


def _salary(job: JobView) -> str:
    if job.salary_min is None and job.salary_max is None:
        return "Not specified"
    parts: list[str] = []
    if job.salary_min is not None:
        parts.append(_money(job.salary_min))
    if job.salary_max is not None:
        if parts:
            parts.append(f"–{_money(job.salary_max)}")
        else:
            parts.append(f"Up to {_money(job.salary_max)}")
    if job.salary_currency:
        parts.insert(0, job.salary_currency)
    result = " ".join(parts)
    return f"{result}/{job.salary_period}" if job.salary_period else result


def _items(values: tuple[str, ...], limit: int = 8) -> str:
    return "\n".join(f"• {html.escape(_short(value, 180))}" for value in values[:limit])


def _tags(job: JobView) -> str:
    values = [job.category_slug, job.workplace_type]
    values.extend(job.required_skills[:4])
    tags = []
    for value in values:
        tag = re.sub(r"[^A-Za-z0-9_]", "", value.replace(" ", "").replace("-", "").title())
        if tag:
            tags.append(f"#{tag}")
    return " ".join(dict.fromkeys(tags))


def format_job_card(job: JobView, *, match: MatchResult | None = None) -> str:
    posted = job.posted_at or job.discovered_at
    age = max(0, (datetime.now(UTC) - posted).days)
    title = html.escape(_short(job.title, 180))
    company = html.escape(_short(job.company, 140))
    lines = [f"🚀 <b>{title}</b>", f"🏢 <b>{company}</b>"]
    lines.append(f"📍 {_label(job.location)} · {_label(job.workplace_type)}")
    lines.append(f"💼 {_label(job.employment_type)} · {_label(job.experience_level)}")
    lines.append(f"💰 {_salary(job)}")
    lines.append(f"🕒 {age}d ago · {html.escape(job.source_name)}")
    if match:
        lines.append(f"🎯 <b>{match.score}% {html.escape(match.label)}</b>")
    return "\n".join(lines)


def format_job_detail(job: JobView, *, match: MatchResult | None = None) -> str:
    sections = [format_job_card(job, match=match)]
    if job.purpose:
        sections.append(f"🎯 <b>ABOUT THE ROLE</b>\n\n{html.escape(_short(job.purpose, 800))}")
    if job.required_skills:
        sections.append(f"🛠️ <b>REQUIRED SKILLS</b>\n\n{_items(job.required_skills, 12)}")
    if job.preferred_skills:
        sections.append(f"⭐ <b>NICE TO HAVE</b>\n\n{_items(job.preferred_skills, 8)}")
    if job.requirements:
        sections.append(f"📋 <b>REQUIREMENTS</b>\n\n{_items(job.requirements)}")
    if job.responsibilities:
        sections.append(f"🎯 <b>RESPONSIBILITIES</b>\n\n{_items(job.responsibilities)}")
    if job.deadline:
        sections.append(f"📅 <b>Deadline:</b> {job.deadline:%B %d, %Y}")
    sections.append(f"🏷️ {_tags(job)}")
    text = "\n\n".join(sections)
    if len(text) > MAX_JOB_TEXT:
        text = text[: MAX_JOB_TEXT - 1].rsplit("\n", 1)[0] + "…"
    return text


def format_alert_job(job: JobView) -> str:
    return f"🔔 <b>New job alert</b>\n\n{format_job_detail(job)}"


def _job_keyboard(job: JobView, *, include_back: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Apply", url=job.apply_url)
    builder.button(
        text="Remove saved" if job.saved else "Save job",
        callback_data=callback("job", "unsave" if job.saved else "save", job.id),
    )
    builder.button(text="Similar jobs", callback_data=callback("job", "similar", job.id))
    if include_back:
        builder.button(text="Back", callback_data=callback("page", "latest", "0"))
    builder.adjust(1, 2, 1)
    return builder.as_markup()


def job_keyboard(job: JobView) -> InlineKeyboardMarkup:
    return _job_keyboard(job)


def page_keyboard(page: SearchPage, kind: str) -> InlineKeyboardMarkup | None:
    if not page.has_previous and not page.has_next:
        return None
    builder = InlineKeyboardBuilder()
    if page.has_previous:
        builder.button(
            text="Previous",
            callback_data=callback("page", kind, str(max(0, page.offset - page.limit))),
        )
    if page.has_next:
        builder.button(
            text="Next", callback_data=callback("page", kind, str(page.offset + page.limit))
        )
    builder.adjust(2)
    return builder.as_markup()


def list_keyboard(page: SearchPage, kind: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for job in page.items:
        builder.button(
            text=f"{_short(job.title, 36)} · {job.company[:20]}",
            callback_data=callback("job", "view", job.id),
        )
    builder.adjust(1)
    paging = page_keyboard(page, kind)
    if paging:
        builder.attach(InlineKeyboardBuilder.from_markup(paging))
    return builder.as_markup()


def main_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="Latest jobs", callback_data=callback("page", "latest", "0"))],
        [InlineKeyboardButton(text="Search", callback_data=callback("profile", "search", "start"))],
        [
            InlineKeyboardButton(
                text="Recommendations", callback_data=callback("page", "recommendations", "0")
            )
        ],
        [InlineKeyboardButton(text="Saved jobs", callback_data=callback("page", "saved", "0"))],
        [InlineKeyboardButton(text="Profile", callback_data=callback("profile", "show", "0"))],
        [InlineKeyboardButton(text="Alerts", callback_data=callback("alert", "list", "0"))],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def profile_keyboard(remote_only: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="Remote only: " + ("on" if remote_only else "off"),
        callback_data=callback("profile", "remote", "toggle"),
    )
    builder.button(text="Edit profile", callback_data=callback("profile", "edit", "start"))
    builder.button(text="Delete my data", callback_data=callback("profile", "delete", "confirm"))
    builder.adjust(1)
    return builder.as_markup()


def search_token(value: str) -> str:
    digest = hashlib.sha256(value.encode()).digest()[:6]
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")
