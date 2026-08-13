from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from job_aggregator.application.discovery import JobDiscoveryService
from job_aggregator.application.localization import Translator


def _user_and_text(event: TelegramObject) -> tuple[int | None, str]:
    if isinstance(event, Message):
        return (event.from_user.id if event.from_user else None), event.text or ""
    if isinstance(event, CallbackQuery):
        return (event.from_user.id if event.from_user else None), event.data or ""
    return None, ""


class UserContextMiddleware(BaseMiddleware):
    def __init__(self, service: JobDiscoveryService) -> None:
        self._service = service

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is not None:
            profile = await self._service.register_user(user.id, user.username, user.language_code)
            data["profile"] = profile
            data["translator"] = Translator(profile.language_code)
        else:
            data["translator"] = Translator()
        return await handler(event, data)


class RateLimitMiddleware(BaseMiddleware):
    """Per-process sliding-window limiter.

    Deployments with multiple bot replicas should replace this with a Redis-backed
    implementation; the middleware API intentionally keeps that boundary isolated.
    """

    def __init__(self, *, normal_limit: int, search_limit: int, window_seconds: int = 60) -> None:
        self._normal_limit = normal_limit
        self._search_limit = search_limit
        self._window = window_seconds
        self._events: dict[tuple[int, str], deque[float]] = defaultdict(deque)

    @staticmethod
    def _bucket(text: str) -> str:
        lowered = text.casefold()
        if lowered.startswith(("/search", "profile:search", "page:search")):
            return "search"
        return "normal"

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user_id, text = _user_and_text(event)
        if user_id is None:
            return await handler(event, data)
        bucket = self._bucket(text)
        limit = self._search_limit if bucket == "search" else self._normal_limit
        now = time.monotonic()
        events = self._events[(user_id, bucket)]
        while events and events[0] <= now - self._window:
            events.popleft()
        if len(events) >= limit:
            translator = data.get("translator", Translator())
            if isinstance(event, CallbackQuery):
                await event.answer(translator.text("rate_limited"), show_alert=True)
            elif isinstance(event, Message):
                await event.answer(translator.text("rate_limited"))
            return None
        events.append(now)
        return await handler(event, data)
