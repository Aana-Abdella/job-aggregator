# Job Aggregator Telegram Bot - System Architecture

Status: Implemented foundation with documented later-phase target state

## 1. Scope and architectural position

This document defines both the long-term platform architecture and the deliberately smaller first implementation phase.

The recommended starting point is a **modular monolith with separate process entrypoints**, not a collection of microservices. The API, Telegram bot, scheduler, workers, and publisher run as separate processes, but share one versioned Python codebase and one set of domain contracts. This preserves operational isolation without introducing distributed-service overhead too early.

### Phase 1 scope

```text
Legal job source
      |
      v
Source adapter / collector
      |
      v
Raw job staging + source-specific normalization
      |
      v
Deterministic deduplication + validation
      |
      v
PostgreSQL normalized job record
      |
      v
Telegram formatter
      |
      v
Transactional posting outbox
      |
      v
Telegram channel publisher
```

Phase 1 does not include AI extraction, personalized matching, subscriptions, a web admin dashboard, or advanced analytics. The domain model and ports allow those capabilities to be added later.

### Success criteria for Phase 1

- At least one terms-compliant source adapter can collect newly published jobs incrementally.
- Re-running a collection does not create or publish deterministic duplicates.
- Raw source data is retained for debugging and reprocessing.
- Normalized jobs satisfy explicit validation rules before becoming publishable.
- Telegram posts are escaped, fit Telegram limits, contain an application URL, and never invent unavailable values.
- Collection and publishing failures are retryable without taking down other sources.
- Secrets are supplied only through environment variables or a deployment secret store.
- Database migrations, unit tests, integration tests, linting, and type checks run in CI.

## 2. System context

### Target architecture

```text
                        +------------------------+
                        | Admin UI (later)       |
                        +-----------+------------+
                                    |
Telegram users ----------------> FastAPI API <---------------- External clients
      |                             |
      v                             v
 aiogram bot                  Application services
      |                             |
      +-----------------------------+
                                    |
                             PostgreSQL (truth)
                                    ^
                                    |
Source scheduler -------------> Collector -> Normalizer -> Deduplicator
                                    |              |
                                    v              v
                              Raw job store   AI processor (later)
                                                       |
                                                       v
                                              Validator / reviewer
                                                       |
                                                       v
                                               Posting outbox
                                                       |
                                                       v
                                           Telegram publisher -> Channel
```

PostgreSQL is the system of record and current durable work queue. Redis holds only short-lived,
expendable API rate-limit counters. Losing Redis cannot lose accepted jobs or posting intent, but
production API readiness fails until shared throttling is restored.

### Deployment units

| Process | Responsibility | Can scale independently |
|---|---|---|
| `api` | REST endpoints, health/readiness, future admin APIs | Yes |
| `bot` | Telegram user commands and interactions | One replica with current long polling |
| `scheduler` | Runs bounded collection on a cadence | Singleton until distributed scheduling leases are added |
| `worker` | Claims posting and notification outboxes and delivers Telegram messages | Yes, through PostgreSQL leases |
| `postgres` | Durable source of truth | Managed service preferred in production |
| `redis` | Distributed API rate-limit counters | Managed service preferred in production |

The initial Docker Compose environment can run all processes. Production can deploy the same images as separate containers.

## 3. Architectural boundaries and responsibilities

### Domain layer

Contains business concepts and policies with no FastAPI, aiogram, SQLAlchemy, Redis, or HTTP dependencies.

- `Job`, `Company`, `Source`, `Skill`, `Category`, and posting entities.
- Job and posting status transitions.
- Normalization value objects such as canonical URL, salary, workplace type, and employment type.
- Publishability rules.
- Deterministic fingerprint inputs.
- Domain errors.

### Application layer

Coordinates use cases through interfaces (ports).

- Run a source collection.
- Stage a raw job.
- Normalize and persist a candidate.
- Detect duplicates.
- Approve or reject a job.
- Create a Telegram posting request.
- Publish a claimed request.
- Search and retrieve jobs.
- Later: save jobs, manage subscriptions, match alerts, and invoke AI extraction.

Transactions are owned by application use cases, not by route handlers or adapters.

### Source adapters

Each source adapter owns source-specific transport and parsing behavior. It must not publish Telegram posts or write directly to normalized tables.

```python
class JobSource(Protocol):
    key: str

    async def health_check(self) -> SourceHealth: ...
    async def fetch_jobs(self, cursor: SourceCursor | None) -> AsyncIterator[JobReference]: ...
    async def fetch_job_details(self, reference: JobReference) -> RawJob: ...
    def normalize(self, raw_job: RawJob) -> JobCandidate: ...
```

Contract notes:

- `fetch_jobs` supports incremental cursors where the source permits them.
- `fetch_job_details` is optional when listing data is complete.
- `normalize` performs source-specific mapping only; common cleanup is centralized.
- Adapters declare rate limits, timeout policy, and required authentication.
- RSS/API adapters are preferred. HTML scraping is used only when permitted. Playwright is a last resort.
- A source integration requires a recorded terms/robots review, attribution requirements, and owner contact in its documentation.

### Common normalization

- Trims and collapses whitespace without damaging meaningful line breaks.
- Resolves relative URLs and removes known tracking parameters.
- Normalizes Unicode, company/title comparison keys, currency codes, and timestamps.
- Maps source values to controlled employment and workplace enums.
- Preserves the original value alongside normalized values when interpretation is uncertain.
- Does not infer salary, deadlines, experience, or remote status from absence.

### Skill extraction and taxonomy

Skill extraction is a staged service, not a fixed keyword list:

1. Match curated `skill_aliases` with case, punctuation, and word-boundary-aware rules.
2. Read authoritative structured skill fields supplied by a source adapter.
3. Resolve aliases to canonical `skills` rows and classify each match as required, preferred, or merely mentioned from its surrounding section.
4. Later, ask the AI extraction service for additional candidates, but accept only schema-valid candidates with source evidence.
5. Send unknown candidates to a taxonomy review queue instead of silently creating public filter values.

The initial catalog includes the technologies listed in the product requirements across programming, frontend, backend, database, DevOps, AI, and Web3, but it is seeded data rather than code. New skills and aliases can be added through migrations initially and the admin taxonomy service later. Extraction stores method, confidence, and evidence in `job_skills`, making results explainable and reprocessable when rules change.

### Duplicate detection

Deduplication is a domain service backed by repository queries. It returns a decision and evidence, not just a boolean.

Decision classes:

- `EXACT`: safe to suppress automatically.
- `PROBABLE`: retain as a candidate for review; do not auto-publish.
- `DISTINCT`: continue processing.

Signals, in descending confidence:

1. Existing `(source_id, external_id)` when external ID is present.
2. Existing canonical application URL.
3. Exact normalized content hash.
4. Same normalized company, normalized title, normalized location, and materially overlapping posting window.
5. Later: weighted text similarity and cross-source identity matching.

The company/title signal is not a unique database constraint because companies legitimately repost roles. It creates a probable match. Every decision stores the matching job ID, signals, algorithm version, and score for auditability.

### AI provider boundary (later phase)

```python
class AIProvider(Protocol):
    async def extract_job(self, request: ExtractionRequest) -> ExtractionResult: ...
```

Implementations may include `OpenAIProvider`, `GeminiProvider`, and `OllamaProvider`. The application depends only on the protocol.

AI output requirements:

- Provider output is parsed into a versioned Pydantic schema.
- Every extracted field supports `value`, `confidence`, and evidence text offsets or quotes where practical.
- Missing source evidence produces `null`, never a guessed value.
- Deterministic parsing runs before AI and authoritative source fields win conflicts.
- Prompts treat scraped content as untrusted data to reduce prompt-injection risk.
- Invalid output is retried narrowly, then dead-lettered for review.
- Prompt version, model, provider, latency, token usage, and output are recorded.

The extraction result is a structured JSON object containing nullable scalar fields, required/preferred skills, likely category, purpose, responsibilities, and requirements. Validation proceeds in four gates: JSON/schema validity, field-level evidence checks, cross-field rules (for example salary range and remote consistency), and publishability policy. AI output is stored as a proposed extraction revision; a validated application service applies accepted fields to the normalized job. This keeps invalid or hallucinated provider output out of canonical columns.

### User feature services (later)

- `JobSearchService` powers API and bot search/filtering over published jobs.
- `SavedJobService` owns idempotent save/remove/list operations.
- `SubscriptionService` owns category, skill, workplace, and employment-type filters.
- `MatchingService` evaluates new published jobs against active subscriptions outside request handlers.
- `NotificationService` writes a durable per-user delivery outbox, applies quiet hours/rate limits, and records delivery results.
- `JobHistoryService` exposes previously published and saved jobs with cursor pagination.

These services reuse catalog IDs and slugs; Telegram commands are presentation adapters rather than a second implementation of filtering logic.

### Admin services (later)

- `ReviewService` exposes raw provenance, normalized values, duplicate evidence, and AI extraction revisions for approval/rejection.
- `SourceManagementService` controls enablement, schedules, health, and source compliance metadata.
- `TaxonomyService` manages categories, skills, aliases, merge operations, and re-extraction requests.
- `ReprocessingService` creates audited, idempotent retry commands for failed or stale stages.
- `ChannelConfigurationService` manages non-secret Telegram channel and formatting settings.
- `StatisticsService` reads aggregated collection, processing, deduplication, and publishing metrics.

Every admin mutation is authorized and appended to an `admin_audit_logs` record with actor, action, target, reason, correlation ID, and before/after metadata. The UI is deferred; these application boundaries and protected APIs are not.

### Telegram formatter

The formatter is a pure application service. Given an approved `JobView`, it returns message text and parse mode.

- Use Telegram HTML parse mode because escaping is simpler to control than MarkdownV2.
- Escape all source-derived content.
- Omit unavailable optional fields by default. A configuration flag may render `Not specified`.
- Never render a salary range unless both interpretation and currency are supported by source evidence.
- Limit list lengths and description size deterministically to remain under Telegram's 4,096-character limit.
- Always retain title, company, application URL, and stable internal job reference when truncating.
- Generate hashtags from controlled category/skill slugs, not raw source strings.
- Unit-test formatting at boundary lengths and with hostile HTML.

### Telegram publisher

- Reads only claimed posting-outbox records.
- Enforces Telegram and per-channel rate limits.
- Stores returned `chat_id` and `message_id` immediately.
- Classifies errors as retryable, terminal, or ambiguous.
- Uses exponential backoff with jitter for retryable errors.
- Does not blindly retry an ambiguous Telegram timeout because the message may have been accepted. It moves the post to `delivery_unknown` for reconciliation, avoiding likely duplicate channel posts.

### Post scheduling

`ready_to_publish` does not have to mean "send immediately." The posting request contains `publish_after`; the scheduler or publisher claims only rows whose time has arrived. Per-channel policy can define cadence, timezone, blackout windows, and ordering. Phase 1 defaults `publish_after` to the current time, while retaining this field so a later editorial schedule does not require redesigning the outbox.

### Telegram user bot

The bot is separate from collectors and workers. Command handlers perform lightweight validation and call query/application services; they never scrape or invoke AI inline.

Target commands:

| Command | Behavior |
|---|---|
| `/start`, `/help` | Onboarding and command help |
| `/jobs`, `/latest` | Cursor-paginated recent jobs |
| `/search <keyword>` | Full-text search with safe limits |
| `/remote` | Remote-only filter |
| `/frontend`, `/backend`, `/fullstack`, `/devops`, `/web3`, `/internship` | Category shortcuts resolved through category slugs |
| `/subscribe`, `/unsubscribe` | Later: interaction-driven subscription management |

Use long polling locally and a verified webhook in production. Webhook requests validate the configured Telegram secret token. Admin commands require a Telegram user ID allowlist and server-side authorization.

## 4. Job lifecycle and processing pipeline

### Job status model

```text
discovered -> staged -> normalized -> duplicate_check
                                    |       |
                                    |       +-> duplicate
                                    v
                                 validated
                                    |
                   +----------------+----------------+
                   v                                 v
             ready_to_publish                    rejected
                   |
                   v
               publishing
              /     |      \
             v      v       v
        published  failed  delivery_unknown
```

AI-related states such as `awaiting_enrichment` and `awaiting_review` are introduced when that phase is implemented. Status changes are validated; arbitrary string updates are not allowed.

### Collection flow

1. The scheduler obtains a lease for a source and creates a `collection_run`.
2. The collector checks source health and applies the source's timeout/rate policy.
3. Listing references are fetched incrementally from the stored cursor.
4. A cheap exact duplicate check suppresses already-seen source IDs/URLs.
5. Details are fetched when needed.
6. A new immutable raw snapshot is inserted into `raw_jobs` unless that exact payload snapshot was already observed.
7. A normalization task maps the raw record to a `JobCandidate` and applies common cleanup.
8. Validation rejects malformed required fields and unsafe/unsupported URLs.
9. Deduplication evaluates all deterministic signals in one transaction.
10. A distinct candidate is persisted to normalized job tables and marked `validated`.
11. Phase 1 automatically promotes valid jobs from trusted source adapters to `ready_to_publish`; other sources can require approval later.
12. The application formats the post and inserts the exact rendered content into a posting-outbox row in the same database transaction as the promotion.
13. The publisher claims outbox rows with `FOR UPDATE SKIP LOCKED` and sends the already-rendered post to Telegram.
14. Success records the Telegram message and sets the job to `published`.
15. Failures update attempt metadata and either schedule retry or enter a terminal/ambiguous state.

### Idempotency and concurrency

- Collection tasks use a unique `(source_id, scheduled_window)` key.
- Raw snapshots use source identity plus payload hash to avoid redundant staging while preserving changed source revisions.
- Normalized exact identifiers use partial unique indexes.
- A transaction claims versioned identity keys, preventing concurrent collectors from inserting the same canonical URL/content identity through different sources.
- Outbox rows are unique per `(job_id, channel_id, format_version)`.
- Workers claim records with database row locks and leases, allowing crashed work to be recovered.
- State updates use optimistic version columns where competing transitions are possible.
- Queue delivery is assumed at least once; all consumers are idempotent.

Telegram's Bot API does not provide a general idempotency key for sending a message. A network timeout after acceptance but before the response is inherently ambiguous. The safe policy is quarantine plus reconciliation, not automatic resend.

## 5. PostgreSQL schema

Use PostgreSQL 16+, SQLAlchemy 2.x, Alembic migrations, UUID primary keys for externally referenced business entities, and UTC `timestamptz` values. Use database enums only when values are truly stable; status-like values can instead use constrained text to make deployments easier. The recommendation below uses constrained text columns managed by migrations.

### Core ingestion and catalog tables

#### `sources`

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` | Primary key |
| `key` | `varchar(80)` | Unique stable adapter key |
| `name` | `varchar(160)` | Display name |
| `base_url` | `text` | Source origin |
| `kind` | `varchar(30)` | `api`, `rss`, `html`, `browser` |
| `enabled` | `boolean` | Default true |
| `trust_level` | `varchar(30)` | Controls auto-publish policy |
| `rate_limit_config` | `jsonb` | Validated adapter configuration, no secrets |
| `cursor_state` | `jsonb` | Incremental collection cursor |
| `last_success_at` | `timestamptz` | Nullable |
| `last_failure_at` | `timestamptz` | Nullable |
| `consecutive_failures` | `integer` | Default 0, non-negative |
| `created_at`, `updated_at` | `timestamptz` | Audit timestamps |

Indexes: unique `key`; partial index on enabled sources.

#### `collection_runs`

Tracks every source execution with status, cursor before/after, counts, timing, and a sanitized error summary. Unique `(source_id, scheduled_for)` prevents duplicate scheduled runs.

#### `raw_jobs`

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` | Primary key |
| `source_id` | `uuid` | FK to `sources` |
| `collection_run_id` | `uuid` | FK to `collection_runs` |
| `external_id` | `text` | Nullable source identity |
| `source_url` | `text` | URL as observed |
| `canonical_url` | `text` | Normalized URL, nullable until parsed |
| `payload` | `jsonb` | Original structured/raw content |
| `payload_hash` | `char(64)` | SHA-256 over canonical payload form |
| `source_posted_at` | `timestamptz` | Nullable |
| `discovered_at` | `timestamptz` | Required |
| `processing_status` | `varchar(30)` | Staging lifecycle |
| `attempt_count` | `integer` | Default 0 |
| `next_attempt_at` | `timestamptz` | Nullable |
| `last_error_code` | `varchar(80)` | Nullable, sanitized |
| `created_at`, `updated_at` | `timestamptz` | Audit timestamps |

Indexes: partial unique `(source_id, external_id, payload_hash)` where external ID is not null; partial unique `(source_id, canonical_url, payload_hash)` where external ID is null and canonical URL is not null; index `(processing_status, next_attempt_at)`; index `payload_hash`; index `(source_id, discovered_at desc)`. A changed source payload therefore creates a new immutable revision rather than overwriting provenance.

#### `companies`

Columns: UUID `id`, `name`, `normalized_name`, nullable `website_url`, nullable `logo_url`, and audit timestamps. Index normalized name. Do not force normalized company name to be unique because unrelated companies can share names; merge through an explicit process later.

#### `categories`

Columns: small integer `id`, unique `slug`, unique display `name`, nullable self-referencing `parent_id`, `is_active`, optional `sort_order`, and timestamps. Seed initial categories as data, not application enums, so categories can be added without code changes.

Initial slugs:

```text
frontend-development, backend-development, full-stack-development,
mobile-development, devops, cloud, cybersecurity, data-science,
machine-learning, ai, blockchain, web3, ui-ux, qa-testing,
product-management, technical-support, internship, freelance, other
```

#### `skills`

Columns: UUID `id`, canonical `name`, unique case-normalized `slug`, optional `skill_group`, `is_active`, and timestamps.

#### `skill_aliases`

Columns: UUID `id`, FK `skill_id`, unique `normalized_alias`, and optional source scope. This supports `React.js`/`ReactJS` -> `React` and lets the taxonomy grow without hard-coded extraction lists.

### Normalized jobs

#### `jobs`

| Column | Type | Constraints/meaning |
|---|---|---|
| `id` | `uuid` | Primary key |
| `external_id` | `text` | Nullable |
| `source_id` | `uuid` | Required FK |
| `raw_job_id` | `uuid` | Required FK to provenance record |
| `source_url` | `text` | Required observed URL |
| `canonical_url` | `text` | Nullable canonical application URL |
| `title` | `varchar(300)` | Required |
| `normalized_title` | `varchar(300)` | Required comparison key |
| `company_id` | `uuid` | Required FK |
| `company_url` | `text` | Nullable source-provided URL |
| `location` | `varchar(300)` | Nullable display text |
| `normalized_location` | `varchar(300)` | Nullable comparison key |
| `remote` | `boolean` | Nullable; null means unknown |
| `workplace_type` | `varchar(20)` | `remote`, `hybrid`, `onsite`, `unknown` |
| `employment_type` | `varchar(30)` | Controlled value or `unknown` |
| `salary_min` | `numeric(14,2)` | Nullable, non-negative |
| `salary_max` | `numeric(14,2)` | Nullable, non-negative and >= min |
| `salary_currency` | `char(3)` | Nullable ISO 4217 code |
| `salary_period` | `varchar(20)` | `hour`, `day`, `week`, `month`, `year`, `project`, `unknown` |
| `salary_text` | `text` | Nullable original text for audit |
| `experience_level` | `varchar(30)` | Controlled value or `unknown` |
| `experience_min_years` | `numeric(4,1)` | Nullable |
| `experience_max_years` | `numeric(4,1)` | Nullable |
| `description` | `text` | Cleaned description |
| `purpose` | `text` | Nullable until extracted |
| `responsibilities` | `text[]` | Empty array by default |
| `requirements` | `text[]` | Empty array by default |
| `category_id` | `smallint` | FK, default `other` |
| `posted_at` | `timestamptz` | Nullable source timestamp |
| `deadline` | `date` | Nullable; job deadlines are usually calendar dates, not instants |
| `discovered_at` | `timestamptz` | Required |
| `processed_at` | `timestamptz` | Nullable |
| `published_at` | `timestamptz` | Nullable |
| `telegram_message_id` | `bigint` | Nullable convenience pointer; canonical record is `telegram_posts` |
| `status` | `varchar(30)` | Required lifecycle state |
| `content_hash` | `char(64)` | Required normalized SHA-256 |
| `dedup_version` | `smallint` | Required algorithm version |
| `row_version` | `integer` | Optimistic concurrency |
| `created_at`, `updated_at` | `timestamptz` | Audit timestamps |

Required constraints:

- Partial unique `(source_id, external_id)` where `external_id is not null`.
- Non-unique index on canonical URL for candidate lookup. Job-specific URLs are claimed transactionally in `job_identity_keys`; shared application URLs are not claimed as exact identities.
- Check salary and experience ranges.
- Check remote consistency: `workplace_type = 'remote'` implies `remote = true`; `unknown` permits null.
- Status and controlled-value checks.

Indexes:

- `(status, posted_at desc nulls last, discovered_at desc)` for queues and recent jobs.
- `(category_id, posted_at desc nulls last)`.
- Partial `(posted_at desc)` where status is `published`.
- `content_hash`.
- `(company_id, normalized_title, normalized_location, posted_at)` for probable duplicates.
- GIN full-text index over a generated `tsvector` combining title, company display name materialized into a search document, description, and skill text. Maintain a dedicated `job_search_documents` table if cross-table updates become cumbersome.

`required_skills`, `nice_to_have_skills`, and `tags` are API/domain fields rather than duplicated arrays in `jobs`. They are represented by normalized relation tables below.

#### `job_skills`

Composite primary key `(job_id, skill_id, kind)`, where kind is `required`, `preferred`, or `mentioned`. Include confidence, extraction method (`source`, `rule`, `ai`, `reviewer`), and evidence. Index `(skill_id, kind, job_id)` for filtering.

#### `tags` and `job_tags`

Tags are optional free-standing discovery labels. `tags` has unique slug/name; `job_tags` has composite primary key. Categories and skills must not be duplicated as uncontrolled tags.

#### `duplicate_matches`

Stores candidate job, matched job, decision, score, `jsonb` signals, dedup algorithm version, and timestamp. Unique candidate/matched/version tuple.

#### `job_identity_keys`

Stores exact, versioned deduplication claims with columns `job_id`, `kind`, `key_hash`, `algorithm_version`, and timestamps. A unique `(kind, key_hash, algorithm_version)` constraint closes the race where two workers process the same cross-source job concurrently. Supported kinds initially include `canonical_job_url` and `normalized_content`; source/external identity remains enforced directly on `jobs`. Adapters must not claim shared application-form URLs as job-specific identities. A uniqueness conflict is converted into an `EXACT` duplicate decision and linked to the owning job.

### Telegram and processing tables

#### `telegram_channels`

Stores channel identity and non-secret formatting configuration. Bot tokens remain in a secret store and are referenced by a configuration key, never stored in plaintext in this table.

#### `telegram_posts`

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` | Primary key/outbox ID |
| `job_id` | `uuid` | FK |
| `channel_id` | `uuid` | FK |
| `format_version` | `smallint` | Reproducible formatting |
| `rendered_content` | `text` | Persist exact message before enqueueing |
| `content_hash` | `char(64)` | Rendered message hash |
| `status` | `varchar(30)` | `pending`, `claimed`, `sent`, `retry`, `failed`, `delivery_unknown` |
| `publish_after` | `timestamptz` | Earliest allowed delivery time |
| `telegram_chat_id` | `bigint` | Nullable |
| `telegram_message_id` | `bigint` | Nullable |
| `attempt_count` | `integer` | Retry accounting |
| `next_attempt_at` | `timestamptz` | Nullable |
| `claimed_by`, `claimed_until` | text/time | Worker lease |
| `last_error_code` | `varchar(80)` | Sanitized classifier |
| `sent_at`, `created_at`, `updated_at` | `timestamptz` | Audit timestamps |

Unique `(job_id, channel_id, format_version)`. Queue index `(status, publish_after, next_attempt_at, created_at)`.

#### `processing_logs`

Append-only domain processing events: entity type/ID, stage, attempt, outcome, duration, structured metadata, correlation ID, and sanitized error details. Operational logs still go to stdout; this table is for business-level audit and admin reprocessing.

#### `ai_extractions` and `admin_audit_logs` (later)

`ai_extractions` stores immutable provider requests/results, schema and prompt versions, evidence, validation outcome, cost/latency metadata, and the applied revision. `admin_audit_logs` stores immutable privileged actions and their targets. Both are designed now but introduced with their feature phases.

### User tables (later)

- `users`: Telegram user identity, locale/timezone, status, consent timestamps, and notification settings.
- `subscriptions`: user plus typed filter definition; normalized child tables can replace JSON filters when query volume requires it.
- `saved_jobs`: unique `(user_id, job_id)` and timestamp.
- `notification_deliveries`: durable per-user alert outbox and delivery state.

Do not collect Telegram profile data that is not needed. Define retention and deletion behavior before enabling user features.

## 6. API architecture

The implemented compatibility contract uses the originally requested `/api` prefix. A future breaking
API revision may introduce `/api/v1`, but it must be added deliberately rather than silently changing
the current clients. Public read endpoints use strict rate limits. Protected endpoints use
authentication plus role/permission checks. Use cursor pagination for mutable job feeds; reserve
offset pagination for small admin lists.

### Public/read API

| Method and path | Purpose |
|---|---|
| `GET /api/jobs` | Filter published jobs by category, skill, remote, workplace type, employment type, source, company, and date |
| `GET /api/jobs/{id}` | Published job detail |
| `GET /api/search?q=` | Ranked full-text job search with the same filters |
| `GET /api/categories` | Active category taxonomy and counts |
| `GET /api/skills` | Skill lookup/autocomplete |
| `GET /api/sources` | Public enabled source metadata and health summary |

Example collection parameters:

```text
?category=backend-development
&skills=python,fastapi
&remote=true
&employment_type=full-time
&sort=posted_at_desc
&limit=20
&cursor=<opaque-signed-cursor>
```

Responses use `{data, page, meta}` envelopes. Cursors are opaque and encode a stable sort tuple such as `(posted_at, discovered_at, id)`. Limit defaults to 20 and is capped at 100.

### Authenticated user API (later)

- `GET/PATCH /api/users/me`
- CRUD `/api/subscriptions`
- `GET/POST/DELETE /api/saved-jobs`
- `GET /api/users/me/notifications`

Telegram WebApp authentication, if introduced, must validate Telegram's signed initialization data server-side. Normal browser admin sessions should use OIDC/OAuth2 rather than Telegram identity by default.

### Admin API (later, designed now)

- `/api/admin/jobs`: review, approve, reject, reprocess, inspect provenance.
- `/api/admin/sources`: enable/disable, schedule, health, legal-review metadata.
- `/api/admin/categories` and `/skills`: taxonomy management and aliases.
- `/api/admin/processing`: failures, dead letters, retry actions.
- `/api/admin/telegram-channels`: non-secret channel configuration and posting state.
- `/api/admin/statistics`: collection, processing, deduplication, and publishing metrics.

Mutating admin requests require authenticated principals, explicit permissions, audit records, CSRF protection for cookie-based sessions, and idempotency keys for retryable commands.

### Validation and errors

- Pydantic request/response schemas are separate from ORM models.
- Unknown filter fields are rejected.
- Error responses follow RFC 9457 Problem Details with stable application error codes and a correlation ID.
- Never expose source payloads, exception traces, credentials, or provider responses through public errors.
- Liveness (`/health/live`) checks only the process; readiness (`/health/ready`) checks required dependencies with short timeouts.

## 7. Recommended repository structure

```text
job-finder/
|-- apps/
|   |-- api/                 # FastAPI composition root
|   |-- bot/                 # aiogram user bot composition root
|   |-- scheduler/           # schedules and source leases
|   |-- worker/              # ARQ collection/processing entrypoint
|   `-- publisher/           # Telegram outbox publisher entrypoint
|-- src/job_aggregator/
|   |-- domain/
|   |   |-- jobs/
|   |   |-- catalog/
|   |   |-- sources/
|   |   |-- publishing/
|   |   `-- users/           # added when user features begin
|   |-- application/
|   |   |-- commands/
|   |   |-- queries/
|   |   |-- ports/
|   |   `-- policies/
|   |-- adapters/
|   |   |-- sources/
|   |   |   |-- rss/
|   |   |   `-- <source_key>/
|   |   |-- ai/              # later provider adapters
|   |   `-- telegram/
|   |-- infrastructure/
|   |   |-- database/
|   |   |   |-- models/
|   |   |   |-- repositories/
|   |   |   `-- migrations/
|   |   |-- queue/
|   |   |-- http/
|   |   |-- observability/
|   |   `-- settings/
|   `-- presentation/
|       |-- api/
|       `-- bot/
|-- tests/
|   |-- unit/
|   |-- integration/
|   |-- contract/
|   |-- fixtures/
|   `-- e2e/
|-- docs/
|   |-- architecture.md
|   |-- adr/
|   |-- sources/
|   `-- runbooks/
|-- infrastructure/
|   |-- docker/
|   `-- scripts/
|-- .github/workflows/
|-- .env.example
|-- docker-compose.yml
|-- alembic.ini
|-- pyproject.toml
|-- README.md
`-- LICENSE
```

Dependency rule:

```text
presentation/adapters/infrastructure -> application -> domain
```

The domain imports nothing from outer layers. Composition roots wire concrete repositories, queues, HTTP clients, and Telegram clients to application ports. Source adapters live in the same distribution initially; extracting a package or service later is possible without changing the domain.

Avoid a generic `common` package. Shared code should have an explicit owner such as `domain`, `infrastructure/http`, or `observability`.

## 8. Technology choices

| Technology | Choice and justification |
|---|---|
| Python | Python 3.12+ for mature scraping, async HTTP, Telegram, API, and data tooling |
| API | FastAPI with Pydantic v2 for typed contracts, OpenAPI, and async request handling |
| ORM/migrations | SQLAlchemy 2.x async + asyncpg + Alembic; explicit repositories and migrations |
| Database | PostgreSQL 16+, strong constraints, JSONB for provenance, arrays, full-text search, and row locking |
| Queue | PostgreSQL outboxes, row locks, and leases for the current durable workload; introduce ARQ/Redis behind application ports only when queue throughput or orchestration requires it |
| Telegram | aiogram 3 for both update handling and Bot API client capabilities |
| HTTP | httpx with one configured client per source, bounded connection pools, explicit timeouts |
| Parsing | Source API/RSS first; BeautifulSoup/selectolax for permitted HTML; Playwright only for genuinely rendered content |
| Reliability | Explicit error classification, durable claim leases, ambiguous-delivery quarantine, and bounded exponential retry delays |
| Settings | pydantic-settings, environment variables, deployment secret store |
| Logging/metrics | Standard-library JSON logs, HTTP correlation IDs, and Prometheus-compatible process/API metrics; OpenTelemetry and external error reporting remain deployment extensions |
| Testing | pytest, pytest-asyncio, respx, migration checks, API middleware tests, and fixture-based domain/Telegram tests; containerized database integration coverage should continue to expand |
| Quality | Ruff for lint/format, mypy strict-enough project config, pre-commit, coverage thresholds |
| Packaging | `pyproject.toml` plus one multi-stage, non-root application image with selectable entrypoint; add a reproducible lock artifact before dependency promotion is automated |
| Delivery | Docker multi-stage non-root image, Docker Compose locally, GitHub Actions for checks/build/migration validation |

Why PostgreSQL queues now: collection is low cadence and publishing already needs transactional
coupling to business state. Database outboxes avoid a second delivery-consistency problem while
retaining horizontal publisher claims. If multi-step workflows, long-running browser jobs, or much
higher throughput become dominant, application ports permit migration to ARQ, Dramatiq, Celery, or
Temporal without moving authoritative business state out of PostgreSQL.

Why not microservices now: a single maintainer gains little from network boundaries, multiple deployment pipelines, schema ownership conflicts, and distributed tracing overhead. Separate processes provide the needed failure and scaling boundaries.

## 9. MVP delivery phases

### Phase 0 - Foundation

- Initialize Git, `pyproject.toml`, lock file, lint/type/test configuration, and CI.
- Add settings validation, JSON logging, correlation IDs, and Docker Compose for PostgreSQL/Redis.
- Establish architecture decision records and source compliance checklist.

Exit: clean checkout can run checks and start dependencies without committed secrets.

### Phase 1A - Domain and persistence

- Implement job/source/company/category/skill domain models and status transitions.
- Add SQLAlchemy models, repositories, unit-of-work boundary, and Alembic migrations.
- Seed categories and initial skill aliases as versioned data.
- Add raw staging, processing audit, dedup evidence, and posting outbox tables.

Exit: migrations round-trip in an integration database; constraints and repository behavior are tested.

### Phase 1B - First source and collection

- Select one API or RSS source only after terms and robots review.
- Implement the `JobSource` contract, HTTP policy, cursor collection, and fixture-based parser tests.
- Persist immutable raw jobs and collection-run statistics.
- Add source-isolated retries, circuit-breaker behavior, and health state.

Exit: repeated fixture/live-sandbox collection is incremental and idempotent; a source failure does not stop other runs.

### Phase 1C - Normalize, validate, and deduplicate

- Implement canonicalization and controlled-value mapping.
- Implement deterministic hash and exact/probable duplicate decisions.
- Add publishability validation and trusted-source auto-approval policy.
- Record every suppressed/probable decision with evidence.

Exit: the same job under source ID, URL, and same-content variants is not inserted or promoted twice; uncertain matches are retained without publishing.

### Phase 1D - Telegram formatting and publishing

- Implement a pure HTML formatter with field omission policy and length budgeting.
- Create scheduled posting-outbox rows transactionally.
- Implement claim leases, Telegram error classification, retries, and ambiguous-delivery quarantine.
- Store exact rendered content and Telegram message IDs.

Exit: approved fixture jobs publish once to a test channel; unavailable fields are not invented; malformed HTML and overlength content are handled.

### Phase 1E - Operational API and hardening

- Expose health/readiness, internal job inspection, and source-run status endpoints.
- Add metrics, dashboards/alerts, backup and restore runbook, dead-letter reprocessing command, and graceful shutdown.
- Run end-to-end tests from source fixture through a mocked Telegram API.
- Perform container and dependency vulnerability scans.

Exit: the pipeline can be operated, diagnosed, restarted, and restored with documented procedures.

### Later phases

1. Public job/search API and user bot browsing commands.
2. AI extraction behind the provider interface, with evidence and review workflow.
3. User profiles, saved jobs, subscriptions, and durable personalized notifications.
4. Admin web UI and taxonomy/source management.
5. Advanced ranking, cross-source fuzzy deduplication, analytics, and additional source adapters.

## 10. Reliability, scalability, and security risks

### Source availability and compliance

Risk: terms change, HTML changes, sources throttle, or access becomes prohibited.

Controls: source-by-source compliance record; API/RSS preference; identifiable user agent where appropriate; conditional requests; per-source concurrency/rate budgets; parser contract fixtures; kill switch; health circuit; no bypass of access controls.

### Duplicate false positives and negatives

Risk: aggressive company/title matching hides valid jobs, while URL variants create repeated posts.

Controls: only high-confidence identifiers auto-suppress; probable matches quarantine; canonicalization is versioned; store evidence; measure duplicate decisions; allow explicit merge/unmerge later.

### At-least-once processing and Telegram ambiguity

Risk: retries create repeated work or duplicate messages; Telegram timeouts may have unknown outcomes.

Controls: database uniqueness, idempotent consumers, outbox, leases, state-machine guards, per-channel serialization, and `delivery_unknown` rather than blind resend.

### Backpressure and source bursts

Risk: a large source saturates detail fetching, Redis, PostgreSQL, or Telegram posting.

Controls: bounded queue sizes, source-specific concurrency, task priorities, connection-pool limits, batch inserts, posting rate limits, and age/queue-depth alerts. Do not enqueue unbounded individual tasks without admission control.

### Search growth

Risk: joins and `%LIKE%` queries become slow as job and user volume grows.

Controls: PostgreSQL generated full-text vectors, cursor pagination, targeted indexes, query plans in tests, and retention/archival. Add OpenSearch only when measured relevance or scale demands it.

### Taxonomy drift

Risk: aliases and categories fragment (`Node`, `Node.js`, `NodeJS`) and degrade filters.

Controls: canonical skills plus aliases, controlled category slugs, extraction provenance, admin merge tools, and versioned taxonomy seeds.

### Time, salary, and location ambiguity

Risk: source-local dates, gross/net salary, period, currency, or remote wording is misrepresented.

Controls: preserve raw values; use nullable fields and `unknown`; store UTC with source timezone metadata; require evidence before structured salary rendering; never infer from omission.

### AI cost and hallucination (later)

Risk: unpredictable cost, invalid JSON, invented values, prompt injection, and model drift.

Controls: deterministic extraction first; strict versioned schema; evidence; confidence thresholds; budget/rate caps; provider timeout/circuit breaker; prompt/model version audit; cache by content hash; human review for low confidence.

### Database and Redis outages

Risk: tasks fail, leases expire, or accepted work is lost.

Controls: PostgreSQL is authoritative; queue messages contain IDs rather than full state; retries are bounded; readiness fails fast; graceful shutdown stops claims and completes/returns leases; production backups and tested restore; Redis persistence/HA based on recovery objectives.

### Security and abuse

Risk: leaked Telegram/database credentials, malicious source content, admin abuse, webhook spoofing, and search scraping.

Controls: secret store/environment injection, `.env` ignored, least-privilege DB roles, non-root containers, outbound host allowlists where feasible, HTML escaping, URL scheme/host validation, webhook secret, admin RBAC and audit, request/body limits, public rate limiting, dependency scanning, and regular token rotation.

### Observability gaps

Risk: the channel silently stops receiving jobs while processes remain alive.

Controls: metrics for jobs discovered/normalized/deduplicated/published/failed, source freshness, queue age, publish latency, and error class; correlation IDs from collection run to Telegram post; alerts on stale source success and pending-outbox age, not only process health.

## 11. Operational standards

- Structured logs go to stdout and never include secrets or complete sensitive payloads.
- Every external call has connect/read/write/pool timeouts.
- Retries are bounded and based on classified failures; validation and authorization failures are not retried.
- Processes handle `SIGTERM`, stop claiming work, release or expire leases, and close clients/pools.
- Database migrations run as a controlled release step, not concurrently in every app process.
- Deployment uses a non-root, read-only-capable image with pinned dependencies and health checks.
- PostgreSQL backups, restore tests, retention, and migration rollback/forward-fix procedures are documented before production use.

## 12. First implementation decisions requiring confirmation

Before Phase 1 code starts, confirm:

1. The first legally accessible source. An RSS feed or documented API is the preferred first adapter.
2. The Telegram test channel ID and whether a separate production channel will be used.
3. Whether valid jobs from the first source auto-publish or require a temporary CLI approval step.
4. The initial deployment target (single VPS/Docker Compose, managed container platform, or another environment).
5. The display policy for absent optional values: omit them (recommended) or show `Not specified`.

These choices affect adapter behavior and operations, but not the domain boundaries defined above.

## 13. Requirements traceability

| Requested design area | Covered in |
|---|---|
| Complete architecture and responsibilities | Sections 2 and 3 |
| Normalized job model, tables, constraints, indexes | Section 5 |
| Extensible categories and skills | Sections 3 and 5 |
| AI provider abstraction and non-hallucination validation | Section 3 |
| Multi-signal, cross-source duplicate detection | Sections 3, 4, and 5 |
| Telegram formatter, scheduler, publisher, and user commands | Sections 3 and 4 |
| User search, filters, subscriptions, alerts, saves, history | Sections 3, 5, and 6 |
| Admin review, configuration, statistics, and reprocessing | Sections 3, 5, and 6 |
| Replaceable source adapters and legal-access controls | Sections 3 and 10 |
| Versioned REST API, pagination, filtering, auth, errors | Section 6 |
| Background workers, retries, failure handling | Sections 2, 4, and 10 |
| Repository structure and dependency direction | Section 7 |
| Technology choices and vendor-lock-in rationale | Section 8 |
| MVP implementation phases and exit criteria | Section 9 |
| Scalability, reliability, observability, and security risks | Sections 10 and 11 |

The architecture deliberately designs later capabilities while keeping implementation Phase 1 limited to source collection, normalization, PostgreSQL persistence, Telegram formatting, and channel publishing.