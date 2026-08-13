# Remotive source review

- Adapter key: `remotive`
- Integration: documented public JSON API at `https://remotive.com/api/remote-jobs`
- Documentation and terms reviewed: 2026-08-12 at `https://remotive.com/remote-jobs/api`
- Technical verification: successful response with current jobs and complete descriptions on 2026-08-12.
- Attribution: every public post must mention Remotive and link to the URL returned by the API.
- Restrictions: do not submit listings to third-party job sites, do not gate listings behind signup/email collection, and do not crawl disallowed application/tracking/detail paths.
- Freshness: public API jobs are delayed by 24 hours by the provider.
- Local policy: request at most once every 15 minutes, cache unchanged payloads by hash, use timeouts, and stop collection on invalid response schemas.

This adapter does not scrape Remotive pages and does not claim direct employer attribution. Disable the source if the published terms change.
