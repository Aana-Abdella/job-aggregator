from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import logging
import os
import socket

import uvicorn

from job_aggregator.application.alerts import AlertDeliveryWorkflow, AlertTelegramGateway
from job_aggregator.application.discovery import JobDiscoveryService, MatchConfiguration
from job_aggregator.application.ports import TelegramGateway
from job_aggregator.application.workflows import collect_source, publish_outbox
from job_aggregator.config import Settings, get_settings
from job_aggregator.domain.policies import PostingRules
from job_aggregator.infrastructure.bot import run_bot
from job_aggregator.infrastructure.db.discovery_repository import (
    SqlAlchemyJobDiscoveryRepository,
)
from job_aggregator.infrastructure.db.repository import SqlAlchemyPipelineRepository
from job_aggregator.infrastructure.db.session import create_engine, create_session_factory
from job_aggregator.infrastructure.logging import configure_logging
from job_aggregator.infrastructure.runtime import run_periodic, shutdown_event
from job_aggregator.infrastructure.telegram import (
    AiogramAlertTelegramGateway,
    AiogramTelegramGateway,
    DryRunAlertTelegramGateway,
    DryRunTelegramGateway,
)
from job_aggregator.sources.remotive import RemotiveSource

logger = logging.getLogger(__name__)


def _worker_id(role: str) -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{role}"


def _posting_rules(settings: Settings) -> PostingRules:
    return PostingRules(
        minimum_quality_score=settings.minimum_quality_score,
        remote_only=settings.remote_only,
    )


async def _run_api() -> None:
    settings = get_settings()
    settings.validate_for("api")
    config = uvicorn.Config(
        "job_aggregator.infrastructure.api:app",
        host=settings.api_host,
        port=settings.api_port,
        log_config=None,
        proxy_headers=bool(settings.api_trusted_proxies),
        forwarded_allow_ips=",".join(settings.api_trusted_proxies) or "127.0.0.1",
    )
    await uvicorn.Server(config).serve()


async def _run(command: str) -> None:
    settings = get_settings()
    configure_logging(settings.log_level, json_output=settings.log_json)
    settings.validate_for(command)
    if command == "api":
        await _run_api()
        return
    engine = create_engine(settings.database_url)
    sessions = create_session_factory(engine)
    repository = SqlAlchemyPipelineRepository(
        sessions,
        channel_id=settings.telegram_channel_id,
        source_min_interval_seconds=settings.remotive_min_request_interval_seconds,
    )
    discovery_repository = SqlAlchemyJobDiscoveryRepository(sessions)
    discovery_service = JobDiscoveryService(
        discovery_repository,
        MatchConfiguration(settings.match_weights, settings.match_thresholds),
        page_size=settings.bot_search_page_size,
    )
    try:
        await repository.bootstrap()
        if command == "bot":
            await run_bot(discovery_service, settings)
            return
        if command == "scheduler":
            source = RemotiveSource(settings.remotive_api_url)
            stop = shutdown_event()

            async def collect() -> object:
                result = await collect_source(
                    source,
                    repository,
                    _posting_rules(settings),
                    limit=settings.collection_limit,
                    max_age_days=settings.max_job_age_days,
                )
                logger.info("collection_cycle_completed", extra=dataclasses.asdict(result))
                return result

            await run_periodic(
                "remotive_collection",
                collect,
                interval_seconds=settings.scheduler_collection_interval_seconds,
                stop=stop,
            )
            return
        if command == "worker":
            publication_gateway: TelegramGateway
            alert_gateway: AlertTelegramGateway
            if settings.telegram_dry_run:
                publication_gateway = DryRunTelegramGateway()
                alert_gateway = DryRunAlertTelegramGateway()
            else:
                assert settings.telegram_bot_token is not None
                publication_gateway = AiogramTelegramGateway(settings.telegram_bot_token)
                alert_gateway = AiogramAlertTelegramGateway(settings.telegram_bot_token)
            stop = shutdown_event()
            worker_id = _worker_id("delivery")
            alert_workflow = AlertDeliveryWorkflow(
                discovery_repository,
                alert_gateway,
                worker_id=worker_id,
                minimum_interval_minutes=settings.alert_minimum_interval_minutes,
                max_attempts=settings.alert_max_attempts,
            )

            async def publish() -> object:
                result = await publish_outbox(
                    repository,
                    publication_gateway,
                    worker_id=worker_id,
                    limit=settings.publish_delivery_limit,
                )
                logger.info(
                    "publication_cycle_completed",
                    extra={"sent": result[0], "failed": result[1]},
                )
                return result

            async def alerts() -> object:
                result = await alert_workflow.run(
                    limit=settings.alert_delivery_limit,
                    lease_seconds=settings.alert_lease_seconds,
                )
                logger.info("alert_cycle_completed", extra=dataclasses.asdict(result))
                return result

            try:
                async with asyncio.TaskGroup() as tasks:
                    tasks.create_task(
                        run_periodic(
                            "channel_publication",
                            publish,
                            interval_seconds=settings.scheduler_publish_interval_seconds,
                            stop=stop,
                        )
                    )
                    tasks.create_task(
                        run_periodic(
                            "alert_delivery",
                            alerts,
                            interval_seconds=settings.scheduler_alert_interval_seconds,
                            stop=stop,
                        )
                    )
            finally:
                for gateway in (publication_gateway, alert_gateway):
                    close = getattr(gateway, "close", None)
                    if close:
                        await close()
            return
        if command in {"collect", "run-once"}:
            source = RemotiveSource(settings.remotive_api_url)
            summary = await collect_source(
                source,
                repository,
                _posting_rules(settings),
                limit=settings.collection_limit,
                max_age_days=settings.max_job_age_days,
            )
            print(json.dumps(dataclasses.asdict(summary), indent=2))
        if command in {"publish", "run-once"}:
            one_shot_gateway: TelegramGateway
            if settings.telegram_dry_run:
                one_shot_gateway = DryRunTelegramGateway()
            else:
                if not settings.telegram_bot_token or not settings.telegram_channel_id:
                    raise RuntimeError(
                        "Telegram token and channel ID are required when dry-run is false"
                    )
                one_shot_gateway = AiogramTelegramGateway(settings.telegram_bot_token)
            try:
                print(
                    await publish_outbox(
                        repository,
                        one_shot_gateway,
                        worker_id=_worker_id("once"),
                    )
                )
            finally:
                close = getattr(one_shot_gateway, "close", None)
                if close:
                    await close()
        if command in {"alerts", "run-once"}:
            one_shot_alert_gateway: AlertTelegramGateway
            if settings.telegram_dry_run:
                one_shot_alert_gateway = DryRunAlertTelegramGateway()
            else:
                if not settings.telegram_bot_token:
                    raise RuntimeError("Telegram token is required when dry-run is false")
                one_shot_alert_gateway = AiogramAlertTelegramGateway(
                    settings.telegram_bot_token
                )
            try:
                result = await AlertDeliveryWorkflow(
                    discovery_repository,
                    one_shot_alert_gateway,
                    worker_id=_worker_id("once"),
                    minimum_interval_minutes=settings.alert_minimum_interval_minutes,
                    max_attempts=settings.alert_max_attempts,
                ).run(
                    limit=settings.alert_delivery_limit,
                    lease_seconds=settings.alert_lease_seconds,
                )
                print(json.dumps(dataclasses.asdict(result), indent=2))
            finally:
                close = getattr(one_shot_alert_gateway, "close", None)
                if close:
                    await close()
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Job aggregation pipeline")
    parser.add_argument(
        "command",
        choices=(
            "api",
            "scheduler",
            "worker",
            "collect",
            "publish",
            "alerts",
            "bot",
            "run-once",
        ),
    )
    args = parser.parse_args()
    asyncio.run(_run(args.command))


if __name__ == "__main__":
    main()
