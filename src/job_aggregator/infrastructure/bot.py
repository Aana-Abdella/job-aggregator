from __future__ import annotations

import html
from dataclasses import replace

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ChatType, ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import BaseStorage
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BotCommand,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from job_aggregator.application.bot_states import AlertSetup, ProfileSetup, SearchSetup
from job_aggregator.application.discovery import (
    JobDiscoveryService,
    JobSearchQuery,
    SearchPage,
    UserProfile,
    parse_search_query,
)
from job_aggregator.application.localization import Translator
from job_aggregator.config import Settings
from job_aggregator.infrastructure.bot_middleware import RateLimitMiddleware, UserContextMiddleware
from job_aggregator.infrastructure.bot_ui import (
    CallbackPayload,
    callback,
    format_job_detail,
    job_keyboard,
    list_keyboard,
    main_keyboard,
    profile_keyboard,
)

CATEGORY_COMMANDS = {
    "frontend": "frontend-development",
    "backend": "backend-development",
    "fullstack": "full-stack-development",
    "devops": "devops",
    "web3": "web3",
    "internship": "internship",
}
EXPERIENCE_LEVELS = {"internship", "entry", "junior", "mid", "senior", "lead", "principal"}
BOT_COMMANDS = (
    BotCommand(command="start", description="Open Job Intelligence"),
    BotCommand(command="help", description="Show help"),
    BotCommand(command="jobs", description="Browse latest jobs"),
    BotCommand(command="latest", description="Browse latest jobs"),
    BotCommand(command="search", description="Search jobs"),
    BotCommand(command="remote", description="Browse remote jobs"),
    BotCommand(command="frontend", description="Browse frontend jobs"),
    BotCommand(command="backend", description="Browse backend jobs"),
    BotCommand(command="fullstack", description="Browse full-stack jobs"),
    BotCommand(command="devops", description="Browse DevOps jobs"),
    BotCommand(command="web3", description="Browse Web3 jobs"),
    BotCommand(command="internship", description="Browse internships"),
    BotCommand(command="subscribe", description="Create a job alert"),
    BotCommand(command="unsubscribe", description="Remove a job alert"),
    BotCommand(command="recommendations", description="Personalized matches"),
    BotCommand(command="saved", description="View saved jobs"),
    BotCommand(command="profile", description="Manage your profile"),
    BotCommand(command="alerts", description="Manage job alerts"),
)


def _private_message(message: Message) -> bool:
    return message.chat.type == ChatType.PRIVATE


def _private_callback(query: CallbackQuery) -> bool:
    return bool(query.message and query.message.chat.type == ChatType.PRIVATE)


async def _show_page(
    target: Message,
    page: SearchPage,
    translator: Translator,
    *,
    kind: str,
    title: str,
) -> None:
    if not page.items:
        await target.answer(translator.text("no_results"), reply_markup=main_keyboard())
        return
    start = page.offset + 1
    end = page.offset + len(page.items)
    text = f"<b>{html.escape(title)}</b>\n{start}-{end} of {page.total}"
    await target.answer(text, reply_markup=list_keyboard(page, kind), parse_mode=ParseMode.HTML)


def _profile_text(profile: UserProfile, translator: Translator) -> str:
    return translator.text(
        "profile_intro",
        role=html.escape(profile.role_title or "Not specified"),
        experience=html.escape(profile.experience_level.replace("_", " ").title()),
        remote="Yes" if profile.remote_only else "No",
        locations=html.escape(", ".join(profile.locations) or "Any"),
        skills=html.escape(", ".join(profile.skills) or "Not specified"),
    )


def create_router(service: JobDiscoveryService, settings: Settings) -> Router:
    router = Router(name="job_discovery_bot")
    router.message.filter(_private_message)
    router.callback_query.filter(_private_callback)
    user_context = UserContextMiddleware(service)
    limiter = RateLimitMiddleware(
        normal_limit=settings.bot_rate_limit_per_minute,
        search_limit=settings.bot_search_rate_limit_per_minute,
    )
    router.message.middleware(user_context)
    router.callback_query.middleware(user_context)
    router.message.middleware(limiter)
    router.callback_query.middleware(limiter)

    @router.message(CommandStart())
    async def start(message: Message, translator: Translator) -> None:
        await message.answer(
            translator.text("welcome"), parse_mode=ParseMode.HTML, reply_markup=main_keyboard()
        )

    @router.message(Command("help"))
    async def help_command(message: Message, translator: Translator) -> None:
        await message.answer(translator.text("help"), parse_mode=ParseMode.HTML)

    async def send_latest(message: Message, translator: Translator, offset: int = 0) -> None:
        await _show_page(
            message,
            await service.latest(offset=offset),
            translator,
            kind="latest",
            title="Latest jobs",
        )

    @router.message(Command("jobs", "latest"))
    async def latest(message: Message, translator: Translator) -> None:
        await send_latest(message, translator)

    @router.message(Command("search"))
    async def search_command(
        message: Message, command: CommandObject, state: FSMContext, translator: Translator
    ) -> None:
        term = (command.args or "").strip()
        if not term:
            await state.set_state(SearchSetup.query)
            await message.answer(translator.text("search_prompt"), parse_mode=ParseMode.HTML)
            return
        await state.update_data(search_query=term)
        _, page = await service.search(term)
        await _show_page(message, page, translator, kind="search", title=f"Search: {term}")

    @router.message(SearchSetup.query)
    async def search_input(message: Message, state: FSMContext, translator: Translator) -> None:
        term = (message.text or "").strip()[:200]
        if not term:
            await message.answer(translator.text("search_prompt"), parse_mode=ParseMode.HTML)
            return
        await state.update_data(search_query=term)
        await state.set_state(None)
        _, page = await service.search(term)
        await _show_page(message, page, translator, kind="search", title=f"Search: {term}")

    @router.message(Command("remote"))
    async def remote(message: Message, translator: Translator) -> None:
        page = await service.filtered(JobSearchQuery(workplace_types=("remote",)))
        await _show_page(message, page, translator, kind="remote", title="Remote jobs")

    @router.message(Command(*CATEGORY_COMMANDS))
    async def category(message: Message, translator: Translator) -> None:
        command_name = (message.text or "").split()[0].lstrip("/").split("@")[0]
        slug = CATEGORY_COMMANDS[command_name]
        page = await service.filtered(JobSearchQuery(categories=(slug,)))
        await _show_page(
            message, page, translator, kind=command_name, title=f"{command_name.title()} jobs"
        )

    @router.message(Command("recommendations"))
    async def recommendations(message: Message, translator: Translator) -> None:
        if message.from_user is None:
            return
        page, _ = await service.recommendations(message.from_user.id)
        await _show_page(message, page, translator, kind="recommendations", title="Recommendations")

    @router.message(Command("saved"))
    async def saved(message: Message, translator: Translator) -> None:
        if message.from_user is None:
            return
        await _show_page(
            message,
            await service.saved(message.from_user.id),
            translator,
            kind="saved",
            title=translator.text("saved"),
        )

    @router.message(Command("profile"))
    async def profile_command(
        message: Message, profile: UserProfile, translator: Translator
    ) -> None:
        await message.answer(
            _profile_text(profile, translator),
            parse_mode=ParseMode.HTML,
            reply_markup=profile_keyboard(profile.remote_only),
        )

    @router.message(Command("alerts", "unsubscribe"))
    async def alerts_command(message: Message, translator: Translator) -> None:
        if message.from_user is None:
            return
        alerts = await service.alerts(message.from_user.id)
        if not alerts:
            await message.answer(
                "No alerts yet. Use /subscribe &lt;query&gt;.", parse_mode=ParseMode.HTML
            )
            return
        rows = []
        for alert in alerts:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"Remove: {alert.name[:35]}",
                        callback_data=callback("alert", "remove", alert.id),
                    )
                ]
            )
        await message.answer(
            translator.text("alerts"), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )

    @router.message(Command("subscribe"))
    async def subscribe(
        message: Message, command: CommandObject, state: FSMContext, translator: Translator
    ) -> None:
        text = (command.args or "").strip()
        if not text:
            await state.set_state(AlertSetup.query)
            await message.answer(translator.text("alert_prompt"), parse_mode=ParseMode.HTML)
            return
        if message.from_user is None:
            return
        query = parse_search_query(text, limit=settings.bot_search_page_size)
        await service.create_alert(message.from_user.id, text, query, "immediate")
        await message.answer(
            translator.text("alert_created", name=html.escape(text[:120]), query=html.escape(text)),
            parse_mode=ParseMode.HTML,
        )

    @router.message(AlertSetup.query)
    async def alert_input(message: Message, state: FSMContext, translator: Translator) -> None:
        text = (message.text or "").strip()[:200]
        if not text or message.from_user is None:
            await message.answer(translator.text("alert_prompt"), parse_mode=ParseMode.HTML)
            return
        await service.create_alert(
            message.from_user.id,
            text,
            parse_search_query(text, limit=settings.bot_search_page_size),
            "immediate",
        )
        await state.clear()
        await message.answer(
            translator.text("alert_created", name=html.escape(text[:120]), query=html.escape(text)),
            parse_mode=ParseMode.HTML,
        )

    @router.message(Command("delete_me"))
    async def delete_me(message: Message, translator: Translator) -> None:
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="Delete permanently",
                        callback_data=callback("profile", "delete", "yes"),
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="Cancel", callback_data=callback("profile", "show", "0")
                    )
                ],
            ]
        )
        await message.answer(translator.text("profile_delete_confirm"), reply_markup=markup)

    @router.message(Command("admin_stats"))
    async def admin_stats(message: Message, translator: Translator) -> None:
        if (
            message.from_user is None
            or message.from_user.id not in settings.telegram_admin_user_ids
        ):
            await message.answer(translator.text("admin_forbidden"))
            return
        stats = await service.statistics()
        body = "\n".join(
            f"{html.escape(name.replace('_', ' ').title())}: <b>{value}</b>"
            for name, value in stats.items()
        )
        await message.answer(translator.text("admin_stats", body=body), parse_mode=ParseMode.HTML)

    @router.callback_query(F.data.startswith("job:"))
    async def job_action(query: CallbackQuery, translator: Translator) -> None:
        payload = CallbackPayload.decode(query.data or "")
        if payload is None or query.from_user is None or not isinstance(query.message, Message):
            await query.answer()
            return
        if payload.action == "view":
            job = await service.job(payload.value, query.from_user.id)
            if job is None:
                await query.answer(translator.text("unknown_job"), show_alert=True)
                return
            await query.message.answer(
                format_job_detail(job),
                parse_mode=ParseMode.HTML,
                reply_markup=job_keyboard(job),
                disable_web_page_preview=True,
            )
        elif payload.action in {"save", "unsave"}:
            changed = await (
                service.save(query.from_user.id, payload.value)
                if payload.action == "save"
                else service.unsave(query.from_user.id, payload.value)
            )
            await query.answer(
                translator.text("saved_ok" if payload.action == "save" else "unsaved_ok"),
                show_alert=not changed,
            )
        elif payload.action == "similar":
            page = await service.similar(payload.value)
            await _show_page(query.message, page, translator, kind="latest", title="Similar jobs")
        await query.answer()

    @router.callback_query(F.data.startswith("page:"))
    async def page_action(query: CallbackQuery, state: FSMContext, translator: Translator) -> None:
        payload = CallbackPayload.decode(query.data or "")
        if payload is None or not isinstance(query.message, Message):
            await query.answer()
            return
        try:
            offset = max(0, int(payload.value))
        except ValueError:
            await query.answer()
            return
        if payload.action == "latest":
            page, title = await service.latest(offset=offset), "Latest jobs"
        elif payload.action == "remote":
            page = await service.filtered(
                JobSearchQuery(workplace_types=("remote",)), offset=offset
            )
            title = "Remote jobs"
        elif payload.action == "saved" and query.from_user:
            page, title = (
                await service.saved(query.from_user.id, offset=offset),
                translator.text("saved"),
            )
        elif payload.action == "recommendations" and query.from_user:
            page, _ = await service.recommendations(query.from_user.id, offset=offset)
            title = "Recommendations"
        elif payload.action == "search":
            term = str((await state.get_data()).get("search_query", ""))
            if not term:
                await query.answer(translator.text("search_prompt"), show_alert=True)
                return
            _, page = await service.search(term, offset=offset)
            title = f"Search: {term}"
        elif payload.action in CATEGORY_COMMANDS:
            page = await service.filtered(
                JobSearchQuery(categories=(CATEGORY_COMMANDS[payload.action],)), offset=offset
            )
            title = f"{payload.action.title()} jobs"
        else:
            await query.answer()
            return
        await _show_page(query.message, page, translator, kind=payload.action, title=title)
        await query.answer()

    @router.callback_query(F.data.startswith("profile:"))
    async def profile_action(
        query: CallbackQuery,
        state: FSMContext,
        profile: UserProfile,
        translator: Translator,
    ) -> None:
        payload = CallbackPayload.decode(query.data or "")
        if payload is None or query.from_user is None or not isinstance(query.message, Message):
            await query.answer()
            return
        if payload.action == "show":
            await query.message.answer(
                _profile_text(profile, translator),
                parse_mode=ParseMode.HTML,
                reply_markup=profile_keyboard(profile.remote_only),
            )
        elif payload.action == "remote":
            updated = await service.update_profile(
                replace(profile, remote_only=not profile.remote_only)
            )
            await query.message.answer(
                _profile_text(updated, translator),
                parse_mode=ParseMode.HTML,
                reply_markup=profile_keyboard(updated.remote_only),
            )
        elif payload.action == "edit":
            await state.set_state(ProfileSetup.role)
            await message_or_callback_answer(query, translator.text("role_prompt"))
        elif payload.action == "search":
            await state.set_state(SearchSetup.query)
            await message_or_callback_answer(
                query, translator.text("search_prompt"), html_mode=True
            )
        elif payload.action == "delete" and payload.value == "confirm":
            await message_or_callback_answer(query, translator.text("profile_delete_confirm"))
        elif payload.action == "delete" and payload.value == "yes":
            await service.delete_profile(query.from_user.id)
            await state.clear()
            await query.message.answer(translator.text("profile_deleted"))
        await query.answer()

    @router.callback_query(F.data.startswith("alert:"))
    async def alert_action(query: CallbackQuery, translator: Translator) -> None:
        payload = CallbackPayload.decode(query.data or "")
        if payload is None or query.from_user is None or not isinstance(query.message, Message):
            await query.answer()
            return
        if payload.action == "list":
            await alerts_command(query.message, translator)
        elif payload.action == "remove":
            removed = await service.remove_alert(query.from_user.id, payload.value)
            await query.answer(
                translator.text("alert_removed") if removed else "Alert not found.", show_alert=True
            )
            return
        await query.answer()

    @router.message(ProfileSetup.role)
    async def profile_role(message: Message, state: FSMContext, translator: Translator) -> None:
        role = (
            None
            if (message.text or "").casefold() == "/skip"
            else (message.text or "").strip()[:160]
        )
        await state.update_data(role_title=role)
        await state.set_state(ProfileSetup.experience)
        await message.answer(translator.text("experience_prompt"))

    @router.message(ProfileSetup.experience)
    async def profile_experience(
        message: Message, state: FSMContext, translator: Translator
    ) -> None:
        value = (message.text or "").casefold().strip()
        if value != "/skip" and value not in EXPERIENCE_LEVELS:
            await message.answer(translator.text("experience_prompt"))
            return
        await state.update_data(experience_level="unknown" if value == "/skip" else value)
        await state.set_state(ProfileSetup.remote)
        await message.answer(translator.text("remote_prompt"))

    @router.message(ProfileSetup.remote)
    async def profile_remote(message: Message, state: FSMContext, translator: Translator) -> None:
        value = (message.text or "").casefold().strip()
        if value not in {"yes", "no", "y", "n"}:
            await message.answer(translator.text("remote_prompt"))
            return
        await state.update_data(remote_only=value in {"yes", "y"})
        await state.set_state(ProfileSetup.locations)
        await message.answer(translator.text("locations_prompt"))

    @router.message(ProfileSetup.locations)
    async def profile_locations(
        message: Message, state: FSMContext, translator: Translator
    ) -> None:
        value = (message.text or "").strip()
        locations = (
            ()
            if value.casefold() == "/skip"
            else tuple(part.strip()[:160] for part in value.split(",") if part.strip())[:20]
        )
        await state.update_data(locations=locations)
        await state.set_state(ProfileSetup.skills)
        await message.answer(translator.text("skills_prompt"))

    @router.message(ProfileSetup.skills)
    async def profile_skills(
        message: Message, state: FSMContext, profile: UserProfile, translator: Translator
    ) -> None:
        value = (message.text or "").strip()
        skills = (
            ()
            if value.casefold() == "/skip"
            else tuple(part.strip()[:160] for part in value.split(",") if part.strip())[:30]
        )
        data = await state.get_data()
        updated = replace(
            profile,
            role_title=data.get("role_title"),
            experience_level=str(data.get("experience_level", "unknown")),
            remote_only=bool(data.get("remote_only", False)),
            locations=tuple(data.get("locations", ())),
            skills=skills,
        )
        await service.update_profile(updated)
        await state.clear()
        await message.answer(translator.text("updated"), reply_markup=main_keyboard())

    return router


async def message_or_callback_answer(
    query: CallbackQuery, text: str, *, html_mode: bool = False
) -> None:
    if isinstance(query.message, Message):
        await query.message.answer(text, parse_mode=ParseMode.HTML if html_mode else None)


def create_dispatcher(
    service: JobDiscoveryService, settings: Settings, storage: BaseStorage | None = None
) -> Dispatcher:
    dispatcher = Dispatcher(storage=storage or MemoryStorage())
    dispatcher.include_router(create_router(service, settings))
    return dispatcher


async def configure_commands(bot: Bot) -> None:
    await bot.set_my_commands(list(BOT_COMMANDS))


async def run_bot(service: JobDiscoveryService, settings: Settings) -> None:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required")
    bot = Bot(token=settings.telegram_bot_token)
    dispatcher = create_dispatcher(service, settings)
    try:
        await configure_commands(bot)
        await dispatcher.start_polling(bot, allowed_updates=dispatcher.resolve_used_update_types())
    finally:
        await bot.session.close()
