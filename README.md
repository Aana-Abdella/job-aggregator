# Job Aggregator

A reliability-first Python pipeline that collects legally accessible job data, preserves raw
provenance, normalizes and classifies it deterministically, prevents exact duplicate publication,
and delivers bounded HTML posts to a Telegram channel through a transactional outbox.

## Current system

```text
Remotive API -> scheduler -> raw_jobs -> deterministic processor -> PostgreSQL outboxes -> worker -> Telegram
Telegram users -> bot -> PostgreSQL
API clients -> FastAPI -> PostgreSQL (Redis-backed request throttling)
```

The optional AI boundary is disabled by default. Ollama structured output is implemented, but its
results are not merged into production job records until the evidence-review policy is enabled.
This intentionally prevents an unavailable or hallucinating model from blocking collection.

## Quick start

1. Install Python 3.12 and create a local environment:
   `python -m venv .venv && .venv/bin/pip install -e '.[dev]'`
2. Copy `.env.example` to `.env`. Keep `TELEGRAM_DRY_RUN=true` initially.
3. Install Docker Compose v2 and start dependencies: `docker compose up -d postgres redis`
4. Apply schema: `.venv/bin/alembic upgrade head`
5. Run one bounded ingestion/delivery cycle: `.venv/bin/job-aggregator run-once`
6. Start the API: `.venv/bin/job-aggregator api`

For the container topology, set production secrets and run `docker compose up -d --build`. The
`migrate` service must complete successfully before application processes start. See
`docs/runbooks/operations.md` for health checks, process commands, backup/restore verification, and
failure recovery.

## Safety and operation

- Secrets are environment-only and `.env` is ignored.
- Raw payloads and processing events are retained for audit and replay.
- Exact identifiers suppress publication; fuzzy/probable matches are logged for review.
- Remotive attribution and the original returned URL are always retained.
- Collection is newest-first, age-bounded, and limited per invocation.
- Public API responses are bounded and admin routes require a constant-time bearer-token check.
- PostgreSQL is authoritative. Redis stores only expendable rate-limit counters.
- A network failure after a Telegram request is quarantined as `delivery_unknown`; it is not
  automatically resent because Telegram may already have accepted it.
- Run tests with `.venv/bin/pytest`; run the CI-equivalent static gates from
  `.github/workflows/ci.yml`.

Long polling permits one active bot replica. The scheduler should also run as one replica until a
distributed scheduling lease is introduced. Publisher delivery can scale horizontally because
claims use database leases and row locking.
