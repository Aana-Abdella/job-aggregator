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
    initial_retry_seconds: int = 5,
    maximum_retry_seconds: int = 300,
) -> None:
    logger.info("periodic_task_started", extra={"task": name, "interval": interval_seconds})
    consecutive_failures = 0
    while not stop.is_set():
        delay = interval_seconds
        try:
            await operation()
            consecutive_failures = 0
        except asyncio.CancelledError:
            raise
        except Exception:
            consecutive_failures += 1
            delay = min(
                interval_seconds,
                maximum_retry_seconds,
                initial_retry_seconds * (2 ** min(consecutive_failures - 1, 8)),
            )
            logger.exception(
                "periodic_task_failed",
                extra={
                    "task": name,
                    "consecutive_failures": consecutive_failures,
                    "retry_in_seconds": delay,
                },
            )
        await wait_interval(stop, delay)
    logger.info("periodic_task_stopped", extra={"task": name})
