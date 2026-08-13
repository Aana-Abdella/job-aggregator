from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from job_aggregator.config import Settings
from job_aggregator.infrastructure import runtime
from job_aggregator.infrastructure.api import (
    ApiMetrics,
    CorrelationMiddleware,
    RateLimitMiddleware,
    create_app,
)


def settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_settings_validate_only_secrets_needed_by_each_process() -> None:
    settings(app_env="production", redis_url=None).validate_for("scheduler")

    with pytest.raises(ValueError, match="REDIS_URL"):
        settings(app_env="production", redis_url=None).validate_for("api")
    with pytest.raises(ValueError, match="API_ADMIN_TOKEN"):
        settings(app_env="production", api_admin_token="short").validate_for("api")
    with pytest.raises(ValueError, match="TELEGRAM_BOT_TOKEN"):
        settings().validate_for("bot")
    with pytest.raises(ValueError, match="TELEGRAM_CHANNEL_ID"):
        settings(
            telegram_dry_run=False,
            telegram_bot_token="token",
        ).validate_for("worker")


def test_api_contract_and_production_docs_policy() -> None:
    app = create_app(
        settings(
            app_env="production",
            api_admin_token="a" * 32,
            redis_url="redis://localhost:6379/15",
        )
    )
    paths = {route.path for route in app.routes}
    assert app.docs_url is None
    assert {
        "/health/live",
        "/health/ready",
        "/metrics",
        "/api/jobs",
        "/api/jobs/{job_id}",
        "/api/search",
        "/api/categories",
        "/api/skills",
        "/api/sources",
        "/api/users/{telegram_user_id}",
        "/api/subscriptions/{telegram_user_id}",
        "/api/admin/statistics",
        "/api/admin/jobs",
        "/api/admin/sources",
        "/api/admin/requeue",
    } <= paths


@pytest.mark.asyncio
async def test_http_middleware_sets_correlation_id_and_enforces_limit() -> None:
    class FakeRedis:
        def __init__(self) -> None:
            self.count = 0

        async def incr(self, _key: str) -> int:
            self.count += 1
            return self.count

        async def expire(self, _key: str, _seconds: int) -> None:
            return None

    app = FastAPI()
    app.state.settings = settings(api_public_rate_limit_per_minute=10)
    app.state.redis = FakeRedis()
    app.state.metrics = ApiMetrics()
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(CorrelationMiddleware)

    @app.get("/resource")
    async def resource() -> dict[str, str]:
        return {"status": "ok"}

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        supplied = str(uuid.uuid4())
        response = await client.get("/resource", headers={"X-Request-ID": supplied})
        assert response.headers["X-Request-ID"] == supplied
        for _ in range(9):
            assert (await client.get("/resource")).status_code == 200
        limited = await client.get("/resource")

    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"
    metrics = app.state.metrics.render()
    assert 'route="/resource",status="200"' in metrics


def test_api_metrics_bound_dynamic_route_labels() -> None:
    metrics = ApiMetrics()
    metrics.observe("GET", f"/api/jobs/{uuid.uuid4()}", 200, 0.125)

    rendered = metrics.render()

    assert 'route="/api/jobs/{job_id}"' in rendered
    assert "job_aggregator_http_requests_total" in rendered
    assert "job_aggregator_http_request_duration_seconds_sum" in rendered


@pytest.mark.asyncio
async def test_periodic_runtime_retries_then_returns_to_regular_cadence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stop = asyncio.Event()
    attempts = 0
    delays: list[int] = []

    async def operation() -> object:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise RuntimeError("transient")
        stop.set()
        return object()

    async def capture_wait(_stop: asyncio.Event, seconds: int) -> None:
        delays.append(seconds)

    monkeypatch.setattr(runtime, "wait_interval", capture_wait)
    await runtime.run_periodic(
        "test",
        operation,
        interval_seconds=60,
        stop=stop,
        initial_retry_seconds=5,
        maximum_retry_seconds=30,
    )

    assert attempts == 3
    assert delays == [5, 10, 60]
