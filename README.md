# Job Aggregator

A reliability-first Python pipeline that collects legally accessible job data, preserves raw
provenance, normalizes and classifies it deterministically, prevents exact duplicate publication,
and delivers bounded HTML posts to a Telegram channel through a transactional outbox.

## Current vertical slice

`Remotive API -> raw_jobs -> deterministic processor -> PostgreSQL -> telegram_posts outbox -> Telegram`

The optional AI boundary is disabled by default. Ollama structured output is implemented, but its
results are not merged into production job records until the evidence-review policy is enabled.
This intentionally prevents an unavailable or hallucinating model from blocking collection.

## Quick start

1. Install Python 3.12 and create a local environment:
   `python -m venv .venv && .venv/bin/pip install -e '.[dev]'`
2. Copy `.env.example` to `.env`. Keep `TELEGRAM_DRY_RUN=true` initially.
3. Start PostgreSQL: `docker compose up -d postgres`
4. Apply schema: `.venv/bin/alembic upgrade head`
5. Run one bounded cycle: `.venv/bin/job-aggregator run-once`

Use `collect` and `publish` independently in production scheduling. A network failure after a
Telegram request is quarantined as `delivery_unknown`; it is not automatically resent because the
API may already have accepted it. Review `docs/architecture.md` and `docs/sources/remotive.md`
before enabling a source or live publication.

## Safety and operation

- Secrets are environment-only and `.env` is ignored.
- Raw payloads and processing events are retained for audit and replay.
- Exact identifiers suppress publication; fuzzy/probable matches are logged for review.
- Remotive attribution and the original returned URL are always retained.
- Collection is newest-first, age-bounded, and limited per invocation.
- Run tests with `.venv/bin/pytest` and quality gates with
  `.venv/bin/ruff check . && .venv/bin/mypy src`.
