from __future__ import annotations

import html
import re
from decimal import Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aiogram import Bot

from job_aggregator.application.discovery import JobView
from job_aggregator.domain.models import ProcessedJob, SkillKind, TelegramMessage
from job_aggregator.infrastructure.bot_ui import format_alert_job, job_keyboard

MAX_MESSAGE_LENGTH = 4096


def _money(value: Decimal) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _tag(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "", value.title().replace(" ", "").replace("-", ""))
    return f"#{cleaned}" if cleaned else ""


def _bullets(values: list[str], *, limit: int = 6) -> str:
    return "\n".join(f"• {html.escape(value)}" for value in values[:limit])


def format_job(job: ProcessedJob) -> TelegramMessage:
    facts = [f"🏢 <b>Company:</b> {html.escape(job.company)}"]
    if job.location:
        facts.append(f"🌍 <b>Location:</b> {html.escape(job.location)}")
    if job.workplace_type.value != "unknown":
        facts.append(f"🏠 <b>Workplace:</b> {job.workplace_type.value.title()}")
    if job.employment_type.value != "unknown":
        facts.append(f"💼 <b>Type:</b> {job.employment_type.value.replace('_', ' ').title()}")
    if job.salary.minimum is not None:
        amount = _money(job.salary.minimum)
        if job.salary.maximum is not None:
            amount += f"-{_money(job.salary.maximum)}"
        currency = f" {job.salary.currency}" if job.salary.currency else ""
        period = (
            f"/{job.salary.period}" if job.salary.period and job.salary.period != "unknown" else ""
        )
        facts.append(f"💰 <b>Salary:</b> {amount}{currency}{period}")
    if job.deadline:
        facts.append(f"📅 <b>Deadline:</b> {job.deadline:%B %d, %Y}")

    sections = [f"🚀 <b>{html.escape(job.title.upper())}</b>", "\n".join(facts)]
    if job.purpose:
        sections.append(f"🎯 <b>ABOUT THE ROLE</b>\n\n{html.escape(job.purpose[:700])}")
    required = [s.canonical_name for s in job.skills if s.kind == SkillKind.REQUIRED]
    preferred = [s.canonical_name for s in job.skills if s.kind == SkillKind.PREFERRED]
    mentioned = [s.canonical_name for s in job.skills if s.kind == SkillKind.MENTIONED]
    if required:
        sections.append(f"🛠️ <b>REQUIRED SKILLS</b>\n\n{_bullets(required, limit=10)}")
    elif mentioned:
        sections.append(f"🛠️ <b>MENTIONED SKILLS</b>\n\n{_bullets(mentioned, limit=10)}")
    if preferred:
        sections.append(f"⭐ <b>NICE TO HAVE</b>\n\n{_bullets(preferred, limit=8)}")
    if job.requirements:
        sections.append(f"📋 <b>REQUIREMENTS</b>\n\n{_bullets(job.requirements)}")
    if job.responsibilities:
        sections.append(f"🎯 <b>RESPONSIBILITIES</b>\n\n{_bullets(job.responsibilities)}")
    tags = [_tag(job.category_slug), _tag(job.workplace_type.value)]
    tags.extend(_tag(skill.canonical_name) for skill in job.skills[:4])
    footer = f"Source: <b>{html.escape(job.source_name)}</b>\n" + " ".join(
        tag for tag in tags if tag
    )
    sections.append(footer)
    text = "\n\n".join(sections)
    if len(text) > MAX_MESSAGE_LENGTH:
        # The button carries the application URL, so trimming optional narrative is safe.
        text = (
            text[: MAX_MESSAGE_LENGTH - 40].rsplit("\n", 1)[0] + "\n\n…\nView the full role below."
        )
    return TelegramMessage(text=text, apply_url=job.canonical_url)


class AiogramTelegramGateway:
    def __init__(self, token: str) -> None:
        from aiogram import Bot

        self._bot: Bot = Bot(token=token)

    async def send(self, chat_id: int | str, message: TelegramMessage) -> tuple[int, int]:
        from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Apply for this job", url=message.apply_url)]
            ]
        )
        sent = await self._bot.send_message(
            chat_id=chat_id,
            text=message.text,
            parse_mode=message.parse_mode,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
        return int(sent.chat.id), sent.message_id

    async def close(self) -> None:
        await self._bot.session.close()


class DryRunTelegramGateway:
    async def send(self, chat_id: int | str, message: TelegramMessage) -> tuple[int, int]:
        print(message.text)
        print(f"\n[Apply for this job] {message.apply_url}")
        return 0, 0


class AiogramAlertTelegramGateway:
    def __init__(self, token: str) -> None:
        from aiogram import Bot

        self._bot: Bot = Bot(token=token)

    async def send_alert(self, telegram_user_id: int, job: JobView) -> int:
        sent = await self._bot.send_message(
            chat_id=telegram_user_id,
            text=format_alert_job(job),
            parse_mode="HTML",
            reply_markup=job_keyboard(job),
            disable_web_page_preview=True,
        )
        return int(sent.message_id)

    async def close(self) -> None:
        await self._bot.session.close()


class DryRunAlertTelegramGateway:
    async def send_alert(self, telegram_user_id: int, job: JobView) -> int:
        print(f"[Alert recipient: {telegram_user_id}]\n{format_alert_job(job)}")
        return 0

    async def close(self) -> None:
        return None
