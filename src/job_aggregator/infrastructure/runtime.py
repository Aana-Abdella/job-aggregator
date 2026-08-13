from __future__ import annotations

import asyncio
import logging
import signal
from collections.abc import Awaitable, Callable
from contextlib import suppress

logger = logging.getLogger(__name__)


def shutdown_event() -> asyncio.Event:
    event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(signum, event.set)
    return event


async def wait_interval(event: asyncio.Event, seconds: int) -> None:
    with suppress(TimeoutError):
        await asyncio.wait_for(event.wait(), timeout=seconds)


async def run_periodic(
    name: str,
    operation: Callable[[], Awaitable[object]],
    *,
    interval_seconds: int,
    stop: asyncio.Event,
) -> None:
    logger.info("periodic_task_started", extra={"task": name, "interval": interval_seconds})
    while not stop.is_set():
        try:
            await operation()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("periodic_task_failed", extra={"task": name})
        await wait_interval(stop, interval_seconds)
    logger.info("periodic_task_stopped", extra={"task": name})