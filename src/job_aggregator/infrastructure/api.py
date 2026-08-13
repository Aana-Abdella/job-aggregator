from __future__ import annotations

import dataclasses
import hmac
import logging
import threading
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, cast

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from job_aggregator.application.discovery import (
    JobDiscoveryService,
    JobSearchQuery,
    MatchConfiguration,
)
from job_aggregator.config import Settings, get_settings
from job_aggregator.infrastructure.db.discovery_repository import (
    SqlAlchemyJobDiscoveryRepository,
)
from job_aggregator.infrastructure.db.operations_repository import (
    SqlAlchemyOperationsRepository,
)
from job_aggregator.infrastructure.db.repository import SqlAlchemyPipelineRepository
from job_aggregator.infrastructure.db.session import create_engine, create_session_factory

logger = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)


class ApiMetrics:
    def __init__(self) -> None:
        self.started_at = time.monotonic()
        self._lock = threading.Lock()
        self._requests: dict[tuple[str, str, int], tuple[int, float]] = {}

    def observe(self, method: str, path: str, status_code: int, duration_seconds: float) -> None:
        route = self._route_label(path)
        key = (method, route, status_code)
        with self._lock:
            count, duration = self._requests.get(key, (0, 0.0))
            self._requests[key] = (count + 1, duration + duration_seconds)

    def render(self) -> str:
        lines = [
            "# HELP job_aggregator_process_uptime_seconds Process uptime in seconds.",
            "# TYPE job_aggregator_process_uptime_seconds gauge",
            f"job_aggregator_process_uptime_seconds {time.monotonic() - self.started_at:.6f}",
            "# HELP job_aggregator_http_requests_total HTTP requests handled.",
            "# TYPE job_aggregator_http_requests_total counter",
            "# HELP job_aggregator_http_request_duration_seconds_sum Total HTTP request duration.",
            "# TYPE job_aggregator_http_request_duration_seconds_sum counter",
        ]
        with self._lock:
            observations = sorted(self._requests.items())
        for (method, route, status_code), (count, duration) in observations:
            labels = f'method="{method}",route="{route}",status="{status_code}"'
            lines.append(f"job_aggregator_http_requests_total{{{labels}}} {count}")
            lines.append(
                f"job_aggregator_http_request_duration_seconds_sum{{{labels}}} {duration:.6f}"
            )
        return "\n".join(lines) + "\n"

    @staticmethod
    def _route_label(path: str) -> str:
        if path.startswith("/api/jobs/"):
            return "/api/jobs/{job_id}"
        if path.startswith("/api/users/"):
            return "/api/users/{telegram_user_id}"
        if path.startswith("/api/subscriptions/"):
            return "/api/subscriptions/{telegram_user_id}"
        if path.startswith("/api/admin/sources/"):
            return "/api/admin/sources/{source_key}"
        return path


class SourceUpdate(BaseModel):
    enabled: bool
    reason: str | None = Field(default=None, max_length=500)


class RequeueRequest(BaseModel):
    entity_type: str = Field(pattern="^(raw_job|telegram_post|notification_delivery)$")
    entity_id: str = Field(max_length=160)
    reason: str = Field(min_length=3, max_length=500)


class CorrelationMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        started = time.monotonic()
        supplied = request.headers.get("x-request-id", "")
        try:
            correlation_id = str(uuid.UUID(supplied))
        except (ValueError, AttributeError):
            correlation_id = str(uuid.uuid4())
        request.state.correlation_id = correlation_id
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("http_request_failed", extra={"correlation_id": correlation_id})
            raise
        duration_seconds = time.monotonic() - started
        response.headers["X-Request-ID"] = correlation_id
        metrics: ApiMetrics = request.app.state.metrics
        metrics.observe(request.method, request.url.path, response.status_code, duration_seconds)
        logger.info(
            "http_request",
            extra={
                "correlation_id": correlation_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": round(duration_seconds * 1000),
            },
        )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path in {"/health/live", "/health/ready"}:
            return await call_next(request)
        settings: Settings = request.app.state.settings
        client = request.client.host if request.client else "unknown"
        is_admin = request.url.path.startswith("/api/admin")
        limit = (
            settings.api_admin_rate_limit_per_minute
            if is_admin
            else settings.api_public_rate_limit_per_minute
        )
        window = int(time.time() // 60)
        key = f"api-rate:{'admin' if is_admin else 'public'}:{client}:{window}"
        redis: Redis | None = request.app.state.redis
        if redis is not None:
            try:
                count = int(await redis.incr(key))
                if count == 1:
                    await redis.expire(key, 61)
                if count > limit:
                    return JSONResponse(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        content={"detail": "Rate limit exceeded"},
                        headers={"Retry-After": "60"},
                    )
            except Exception:
                logger.exception("api_rate_limit_unavailable")
                if settings.app_env.casefold() in {"production", "staging"}:
                    return JSONResponse(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        content={"detail": "Rate limiter unavailable"},
                    )
        return await call_next(request)


def _admin_actor(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    settings: Settings = request.app.state.settings
    expected = settings.api_admin_token
    if not expected or credentials is None or credentials.scheme.casefold() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")
    if not hmac.compare_digest(credentials.credentials, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")
    return "api-admin"


def _discovery(request: Request) -> JobDiscoveryService:
    return cast(JobDiscoveryService, request.app.state.discovery)


def _operations(request: Request) -> SqlAlchemyOperationsRepository:
    return cast(SqlAlchemyOperationsRepository, request.app.state.operations)


def _job_query(
    q: str | None,
    category: list[str],
    skill: list[str],
    experience_level: list[str],
    location: list[str],
    workplace_type: list[str],
    employment_type: list[str],
    offset: int,
    limit: int,
) -> JobSearchQuery:
    return JobSearchQuery(
        text=q,
        categories=tuple(category),
        skills=tuple(skill),
        experience_levels=tuple(experience_level),
        locations=tuple(location),
        workplace_types=tuple(workplace_type),
        employment_types=tuple(employment_type),
        offset=offset,
        limit=limit,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or get_settings()
    try:
        resolved.validate_for("api")
    except ValueError as error:
        raise RuntimeError(str(error)) from error

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(resolved.database_url)
        sessions = create_session_factory(engine)
        pipeline = SqlAlchemyPipelineRepository(
            sessions,
            channel_id=resolved.telegram_channel_id,
            source_min_interval_seconds=resolved.remotive_min_request_interval_seconds,
        )
        await pipeline.bootstrap()
        app.state.engine = engine
        app.state.redis = Redis.from_url(resolved.redis_url) if resolved.redis_url else None
        app.state.discovery = JobDiscoveryService(
            SqlAlchemyJobDiscoveryRepository(sessions),
            MatchConfiguration(resolved.match_weights, resolved.match_thresholds),
            page_size=resolved.bot_search_page_size,
        )
        app.state.operations = SqlAlchemyOperationsRepository(sessions)
        try:
            yield
        finally:
            if app.state.redis is not None:
                await app.state.redis.aclose()
            await engine.dispose()

    app = FastAPI(
        title="Job Aggregator API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if resolved.app_env.casefold() != "production" else None,
        redoc_url=None,
    )
    app.state.settings = resolved
    app.state.metrics = ApiMetrics()
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(CorrelationMiddleware)

    @app.get("/health/live", tags=["operations"])
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["operations"])
    async def ready(request: Request) -> Response:
        checks: dict[str, str] = {}
        engine: AsyncEngine = request.app.state.engine
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            checks["postgres"] = "ok"
        except Exception:
            checks["postgres"] = "unavailable"
        redis: Redis | None = request.app.state.redis
        if redis is None:
            checks["redis"] = "disabled"
        else:
            try:
                await redis.ping()
                checks["redis"] = "ok"
            except Exception:
                checks["redis"] = "unavailable"
        healthy = checks["postgres"] == "ok" and checks["redis"] in {"ok", "disabled"}
        return JSONResponse(
            status_code=200 if healthy else 503,
            content={"status": "ready" if healthy else "not_ready", "checks": checks},
        )

    @app.get("/metrics", include_in_schema=False)
    async def metrics(request: Request) -> Response:
        collector: ApiMetrics = request.app.state.metrics
        return Response(
            content=collector.render(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    @app.get("/api/jobs", tags=["jobs"])
    @app.get("/api/search", tags=["jobs"])
    async def jobs(
        service: Annotated[JobDiscoveryService, Depends(_discovery)],
        q: Annotated[str | None, Query(max_length=200)] = None,
        category: Annotated[list[str] | None, Query()] = None,
        skill: Annotated[list[str] | None, Query()] = None,
        experience_level: Annotated[list[str] | None, Query()] = None,
        location: Annotated[list[str] | None, Query()] = None,
        workplace_type: Annotated[list[str] | None, Query()] = None,
        employment_type: Annotated[list[str] | None, Query()] = None,
        offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
        limit: Annotated[int, Query(ge=1, le=20)] = 20,
    ) -> dict[str, Any]:
        page = await service.filtered(
            _job_query(
                q,
                category or [],
                skill or [],
                experience_level or [],
                location or [],
                workplace_type or [],
                employment_type or [],
                offset,
                limit,
            ),
            offset=offset,
        )
        return dataclasses.asdict(page)

    @app.get("/api/jobs/{job_id}", tags=["jobs"])
    async def job(job_id: str, service: Annotated[JobDiscoveryService, Depends(_discovery)]) -> Any:
        result = await service.job(job_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return dataclasses.asdict(result)

    @app.get("/api/categories", tags=["catalog"])
    async def categories(
        repository: Annotated[SqlAlchemyOperationsRepository, Depends(_operations)],
    ) -> Any:
        return await repository.categories()

    @app.get("/api/skills", tags=["catalog"])
    async def skills(
        repository: Annotated[SqlAlchemyOperationsRepository, Depends(_operations)],
        q: Annotated[str | None, Query(max_length=100)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 100,
    ) -> Any:
        return await repository.skills(q, limit)

    @app.get("/api/sources", tags=["catalog"])
    async def sources(
        repository: Annotated[SqlAlchemyOperationsRepository, Depends(_operations)],
    ) -> Any:
        return await repository.sources()

    @app.get("/api/users/{telegram_user_id}", tags=["users"])
    async def user(
        telegram_user_id: int,
        service: Annotated[JobDiscoveryService, Depends(_discovery)],
        _actor: Annotated[str, Depends(_admin_actor)],
    ) -> Any:
        profile = await service.profile(telegram_user_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="User not found")
        return dataclasses.asdict(profile)

    @app.get("/api/subscriptions/{telegram_user_id}", tags=["users"])
    async def subscriptions(
        telegram_user_id: int,
        service: Annotated[JobDiscoveryService, Depends(_discovery)],
        _actor: Annotated[str, Depends(_admin_actor)],
    ) -> Any:
        return [dataclasses.asdict(item) for item in await service.alerts(telegram_user_id)]

    @app.get("/api/admin/statistics", tags=["admin"])
    async def statistics(
        service: Annotated[JobDiscoveryService, Depends(_discovery)],
        _actor: Annotated[str, Depends(_admin_actor)],
    ) -> Any:
        return await service.statistics()

    @app.get("/api/admin/jobs", tags=["admin"])
    async def admin_jobs(
        repository: Annotated[SqlAlchemyOperationsRepository, Depends(_operations)],
        _actor: Annotated[str, Depends(_admin_actor)],
        job_status: Annotated[str | None, Query(alias="status", max_length=30)] = None,
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> Any:
        return await repository.admin_jobs(job_status, offset, limit)

    @app.get("/api/admin/sources", tags=["admin"])
    async def admin_sources(
        repository: Annotated[SqlAlchemyOperationsRepository, Depends(_operations)],
        _actor: Annotated[str, Depends(_admin_actor)],
    ) -> Any:
        return await repository.sources(include_disabled=True)

    @app.patch("/api/admin/sources/{source_key}", tags=["admin"])
    async def update_source(
        source_key: str,
        payload: SourceUpdate,
        request: Request,
        repository: Annotated[SqlAlchemyOperationsRepository, Depends(_operations)],
        actor: Annotated[str, Depends(_admin_actor)],
    ) -> Any:
        changed = await repository.set_source_enabled(
            source_key,
            payload.enabled,
            actor=actor,
            reason=payload.reason,
            correlation_id=uuid.UUID(request.state.correlation_id),
        )
        if not changed:
            raise HTTPException(status_code=404, detail="Source not found")
        return {"key": source_key, "enabled": payload.enabled}

    @app.post("/api/admin/requeue", tags=["admin"])
    async def requeue(
        payload: RequeueRequest,
        request: Request,
        repository: Annotated[SqlAlchemyOperationsRepository, Depends(_operations)],
        actor: Annotated[str, Depends(_admin_actor)],
    ) -> Any:
        changed = await repository.requeue(
            payload.entity_type,
            payload.entity_id,
            actor=actor,
            reason=payload.reason,
            correlation_id=uuid.UUID(request.state.correlation_id),
        )
        if not changed:
            raise HTTPException(status_code=409, detail="Entity cannot be requeued")
        return {"status": "queued"}

    return app


app = create_app()