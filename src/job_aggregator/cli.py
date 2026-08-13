from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import socket

from job_aggregator.application.alerts import AlertDeliveryWorkflow, AlertTelegramGateway
from job_aggregator.application.discovery import JobDiscoveryService, MatchConfiguration
from job_aggregator.application.ports import TelegramGateway
from job_aggregator.application.workflows import collect_source, publish_outbox
from job_aggregator.config import get_settings
from job_aggregator.domain.policies import PostingRules
from job_aggregator.infrastructure.bot import run_bot
from job_aggregator.infrastructure.db.discovery_repository import (
    SqlAlchemyJobDiscoveryRepository,
)
from job_aggregator.infrastructure.db.repository import SqlAlchemyPipelineRepository
from job_aggregator.infrastructure.db.session import create_engine, create_session_factory
from job_aggregator.infrastructure.telegram import (
    AiogramAlertTelegramGateway,
    AiogramTelegramGateway,
    DryRunAlertTelegramGateway,
    DryRunTelegramGateway,
)
from job_aggregator.sources.remotive import RemotiveSource


async def _run(command: str) -> None:
    settings = get_settings()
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
        if command in {"collect", "run-once"}:
            source = RemotiveSource(settings.remotive_api_url)
            summary = await collect_source(
                source,
                repository,
                PostingRules(
                    minimum_quality_score=settings.minimum_quality_score,
                    remote_only=settings.remote_only,
                ),
                limit=settings.collection_limit,
                max_age_days=settings.max_job_age_days,
            )
            print(json.dumps(dataclasses.asdict(summary), indent=2))
        if command in {"publish", "run-once"}:
            gateway: TelegramGateway
            if settings.telegram_dry_run:
                gateway = DryRunTelegramGateway()
            else:
                if not settings.telegram_bot_token or not settings.telegram_channel_id:
                    raise RuntimeError(
                        "Telegram token and channel ID are required when dry-run is false"
                    )
                gateway = AiogramTelegramGateway(settings.telegram_bot_token)
            try:
                print(await publish_outbox(repository, gateway, worker_id=socket.gethostname()))
            finally:
                close = getattr(gateway, "close", None)
                if close:
                    await close()
        if command in {"alerts", "run-once"}:
            alert_gateway: AlertTelegramGateway
            if settings.telegram_dry_run:
                alert_gateway = DryRunAlertTelegramGateway()
            else:
                if not settings.telegram_bot_token:
                    raise RuntimeError("Telegram token is required when dry-run is false")
                alert_gateway = AiogramAlertTelegramGateway(settings.telegram_bot_token)
            try:
                result = await AlertDeliveryWorkflow(
                    discovery_repository,
                    alert_gateway,
                    worker_id=socket.gethostname(),
                    minimum_interval_minutes=settings.alert_minimum_interval_minutes,
                    max_attempts=settings.alert_max_attempts,
                ).run(
                    limit=settings.alert_delivery_limit,
                    lease_seconds=settings.alert_lease_seconds,
                )
                print(json.dumps(dataclasses.asdict(result), indent=2))
            finally:
                close = getattr(alert_gateway, "close", None)
                if close:
                    await close()
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Job aggregation pipeline")
    parser.add_argument("command", choices=("collect", "publish", "alerts", "bot", "run-once"))
    args = parser.parse_args()
    asyncio.run(_run(args.command))


if __name__ == "__main__":
    main()
