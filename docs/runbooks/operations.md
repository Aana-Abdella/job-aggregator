# Operations Runbook

## Process topology

The same immutable image exposes five production roles:

| Role | Command | Replica guidance |
|---|---|---|
| Migration | `alembic upgrade head` | Run once before deployment |
| API | `job-aggregator api` | Horizontally scalable with shared Redis |
| Scheduler | `job-aggregator scheduler` | One replica until distributed source scheduling is added |
| Worker | `job-aggregator worker` | Horizontally scalable; PostgreSQL leases protect claims |
| Bot | `job-aggregator bot` | One replica while using long polling |

PostgreSQL is authoritative. Redis holds disposable API rate-limit counters only. The API fails
readiness when either dependency is unavailable because production throttling must be shared across
replicas.

## Deployment

1. Provision PostgreSQL 16+ and Redis 7+ with private networking and persistent PostgreSQL storage.
2. Load secrets from the deployment secret store. Set `APP_ENV=production`, a random
   `API_ADMIN_TOKEN` of at least 32 characters, Telegram credentials, and non-default database
   credentials. Keep `.env` out of images and version control.
3. Build the image: `docker build -t job-aggregator:<release> .`.
4. Run `alembic upgrade head` using the release image and production database URL.
5. Start API, scheduler, worker, and bot roles. Do not start application roles when migration fails.
6. Route only the API port through TLS termination. Do not expose PostgreSQL or Redis publicly.
7. Probe `GET /health/live` for liveness and `GET /health/ready` for traffic readiness.

The repository Compose file is a single-host reference topology. It requires the Docker Compose v2
plugin. It intentionally keeps Telegram in dry-run mode unless explicitly overridden.

## API security and diagnostics

- Public endpoints are under `/api`; admin endpoints are under `/api/admin`.
- Send `Authorization: Bearer <API_ADMIN_TOKEN>` to admin endpoints.
- API documentation is disabled when `APP_ENV=production`.
- Preserve or generate `X-Request-ID` at the edge and include it in incident searches.
- Scrape `GET /metrics`. Alert on sustained 5xx responses, readiness failures, source failure
  counts, old pending outbox rows, and dead-letter growth.
- Configure `API_TRUSTED_PROXIES` before trusting forwarded client addresses. Without it, Uvicorn
  trusts only loopback proxy headers.

## Failure recovery

- Scheduler and worker loops retry transient failures with bounded exponential delays and return to
  their configured cadence after success.
- A worker crash leaves a lease that can be reclaimed after expiry.
- Telegram delivery timeouts enter `delivery_unknown`. Do not blindly requeue them; reconcile the
  channel first because Telegram may have accepted the message.
- Use `POST /api/admin/requeue` for explicitly reviewed `failed` jobs or `dead_letter` alerts.
- Disable an unhealthy source with `PATCH /api/admin/sources/{source_id}` while investigating.

## Backup and restore

Create encrypted PostgreSQL backups using the platform's managed backup system or `pg_dump` in
custom format. Redis does not require backup for application correctness.

At least monthly, restore the latest backup into an isolated PostgreSQL instance, run
`alembic upgrade head`, and verify:

1. `GET /health/ready` reports healthy against the restored database.
2. Job, user, subscription, posting, and processing-log row counts are plausible.
3. A dry-run worker can claim and complete an eligible test record.
4. No live Telegram token or public channel ID is present in the restore environment.

Record restore duration and compare it with the deployment recovery-time objective. A backup that
has not passed a restore test is not a verified backup.

## Release checks

Run the same checks as CI before tagging a release:

```bash
.venv/bin/ruff check src/job_aggregator/application src/job_aggregator/domain \
  src/job_aggregator/infrastructure src/job_aggregator/sources \
  src/job_aggregator/cli.py src/job_aggregator/config.py tests
.venv/bin/mypy src/job_aggregator/application src/job_aggregator/domain \
  src/job_aggregator/infrastructure src/job_aggregator/sources \
  src/job_aggregator/cli.py src/job_aggregator/config.py
.venv/bin/pytest
docker build -t job-aggregator:release-candidate .
```

Then apply all migrations to a disposable PostgreSQL database and smoke-test live and ready health
from the built image.