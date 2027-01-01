# PromptRelay Console v2

Product requirements and integration design

Status: Implemented as a local prototype, pending deployment validation

Scope: Web console and supporting gateway APIs

## 1. Product summary

Console v2 turns the existing PromptRelay overview into a workspace for understanding and operating model traffic. Platform operators can investigate changes in latency and fallback behavior, inspect provider availability, review team budgets and manage route configurations. Application developers can test model aliases in a streaming playground and revisit their recent requests.

The first release should serve a single gateway deployment backed by the existing local SQLite ledger, with optional Redis request quotas. The console should make its data freshness and deployment limits visible. Distributed accounting and multi-deployment aggregation are outside this release.

## 2. Problem and purpose

The current console shows process-level counters, configured routes and a short in-memory activity list. Operators cannot answer historical questions, compare spending across teams or change routes from the interface. Developers must use separate tools to inspect usage and test a request.

Console v2 should reduce the time needed to answer three questions. What is happening now? What changed over the selected period? What configuration or follow-up action is appropriate?

## 3. Users and jobs

- Platform operator — investigate service degradation, compare providers and publish a route change.
- Team lead — review monthly token and estimated USD usage against a configured allowance.
- Application developer — select an alias, send a streaming or non-streaming request and inspect the result.
- Product owner — review adoption and release acceptance using aggregate usage and documented limitations.

## 4. Goals and scope

The release should provide historical analytics, provider health, budget visibility, route editing and a richer playground. All views should work with the existing gateway API and preserve current routing, accounting and streaming behavior.

The initial scope excludes model training, automatic model selection, invoice generation, multi-region coordination and full conversation management. Provider-side health endpoints and guaranteed billing accuracy are outside the console’s control.

## 5. Navigation and experience

The sidebar contains Overview, Analytics, Providers, Budgets, Routes and Playground. Overview summarizes the selected time window and links to the relevant detail view. Each page retains its time range and filters in the URL when appropriate.

Use consistent loading, empty, partial-data and error states. Show the last successful refresh time. Keep the previous successful result visible during refresh and clearly mark it stale if the refresh fails. On narrow screens, stack cards and allow tables to scroll horizontally. All controls need keyboard operation and visible labels.

## 6. Overview

Show requests, reported tokens, fallback attempts and reconciled estimated USD cost. Add a request-volume chart and a latency trend for the selected period. Display a provider summary and links to unresolved accounting items.

Default to the last hour. Support 1 hour, 24 hours, 7 days and a custom interval. Clearly distinguish counts for the selected interval from monthly budget totals. When cost accounting is disabled, show “Not configured” for cost instead of implying zero spend.

Acceptance requires the cards and charts to agree with the same underlying event window. Changing the interval must refresh the view and display the selected timezone.

## 7. Analytics

Provide request volume, success and error counts, p50 and p95 gateway latency, reported input and output tokens, fallback attempts and estimated reconciled cost over time. Support filters for team, model alias, provider and response outcome where the stored data supports them.

Use UTC for storage and show the display timezone in the interface. Choose bucket sizes based on the requested range. Empty buckets should show zero counts while missing measurements should remain unavailable. Percentiles must be computed from request durations or mergeable distributions, never by averaging percentiles.

Allow users to inspect a bucket’s underlying requests through a paginated activity table. Export the filtered aggregate series as CSV. Explain whether results are complete or limited by retention.

## 8. Provider health

Show each configured provider’s recent request success rate, latency, attempt count, fallback count and most recent observed result. Separate observed traffic health from configuration presence.

Use Healthy, Degraded and Unknown as proposed states. Unknown applies when there is insufficient recent traffic. Degraded thresholds should be configurable and documented before rollout. Display the sample window and count beside the state.

A detail view should show recent attempts and the route aliases using that provider. No background paid inference probes are required for the first release. A manual test request may use the playground and can incur provider charges.

## 9. Budget dashboard

List teams with a monthly UTC period, configured token allowance, configured USD limit, reconciled usage, outstanding reservations and remaining allowance. Show separate states for disabled budgets, missing prices and pending reconciliation.

The team detail view should include daily usage, estimated cost by provider and a list of unresolved reservations. Provide filters and links to the existing reconciliation workflow. Do not present estimates as invoices.

Acceptance requires totals to match the ledger for the selected month. Pending reservations must contribute to the displayed committed allowance. If reported usage exceeds a reservation, show the resulting overage without hiding it.

## 10. Route editor

Show each alias with its primary provider and ordered fallbacks. Users can create or rename an alias, change a model, reorder routes and remove an unused alias. The editor should display a draft and a summary of changes before publication.

Validate provider names, required model identifiers, duplicate entries and the current limit of three dispatch attempts. Flag incompatible streaming routes and missing price entries when monetary budgets are enabled. Renaming or removing an alias should show affected references where available.

Publishing creates a new configuration revision and returns its identifier. Use the expected revision to detect concurrent edits. If the revision changed, show the latest configuration and allow the user to reapply the draft. Keep a revision history and allow restoration as a new revision.

The gateway should load the published revision for new requests. In-flight requests continue using the route snapshot they started with. The first release should retain an export of the active configuration in the current routes JSON format.

## 11. Playground

Let developers choose an alias, enter a message, add conversation turns and adjust supported generation options such as maximum output tokens and temperature. Offer streaming and non-streaming modes when the selected route supports them.

Show partial output as it arrives, a stop action, elapsed time, selected provider when reported and token usage when available. If a stream is interrupted, keep the received text and label the interruption. Display normalized errors and a request identifier when available.

Keep a user-controlled local session history with clear and reload actions. Avoid sending history to the gateway unless the user includes it in a new request. Indicate that provider requests may incur cost. Disable unsupported options based on route capabilities.

## 12. Integration architecture

The browser console calls versioned console APIs on the FastAPI gateway. The gateway remains the source of truth for routing, quotas, usage and request execution. Existing chat clients continue using POST /v1/chat/completions.

Introduce a console service layer that reads normalized request and attempt events, the ledger and route revisions. The service returns bounded, paginated results. Existing /metrics and OTLP tracing remain available for external monitoring.

For the initial deployment, store request metadata and route revisions in SQLite alongside the usage ledger using separate tables. Record only the fields needed for analytics. Keep prompt and response text out of the analytics event store. The current in-memory activity list can remain a fast recent view.

Use a single route repository abstraction for reads and publication. Import routes.json as the initial revision when no published revision exists. Document the migration and provide an export path for operators who still use file-based configuration.

## 13. Proposed API contracts

These endpoints are proposals for v2. Finalize schemas and error codes during implementation.

| Endpoint | Purpose |
| --- | --- |
| GET /console/v2/overview | Windowed totals, trends, freshness and data coverage |
| GET /console/v2/analytics | Bucketed series with filters and interval |
| GET /console/v2/requests | Cursor-paginated request metadata |
| GET /console/v2/providers | Observed provider health and sample counts |
| GET /console/v2/budgets | Monthly team limits, usage and pending reservations |
| GET /console/v2/routes | Active route revision and alias definitions |
| POST /console/v2/routes/validate | Validate a draft without publishing |
| PUT /console/v2/routes | Publish a revision with the expected revision ID |
| GET /console/v2/routes/revisions | List revisions and change summaries |
| POST /console/v2/routes/revisions/{id}/restore | Publish a prior configuration as a new revision |

Analytics requests should accept start and end timestamps, a bucket interval and optional filters. Responses should include the effective window, timezone, freshness timestamp and a data-coverage indicator. Reject invalid windows with a clear validation error.

Route publication should return the new revision and active configuration. A stale expected revision should return a conflict with the current revision ID. Chat responses may add a request ID and provider metadata without changing existing response fields.

## 14. Data model and accounting

Request events should include request ID, start and finish times, team, alias, final outcome, duration, stream flag, reported token counts and accounting status. Attempt events should include request ID, attempt index, provider, model, outcome and elapsed time.

Budget views should read the ledger’s actual and reserved values. Keep token and USD accounting separate. Store monetary values in integer micro-USD and identify estimates that remain pending. If a provider reports no usage, preserve the reservation and show the pending state.

Route revisions should include a revision ID, creation time, parent revision, ordered definitions and a change summary. Publication must be atomic so a request observes one complete revision.

Define a configurable retention period for analytics events and document the effect of pruning. Budget ledger records follow their own retention policy. Before pruning, preserve any aggregates required by the agreed reporting window.

## 15. Reliability and performance

Console reads should use indexed time and team fields, bounded page sizes and precomputed rollups where needed. Avoid making provider calls to render a page. Report partial data when a dependency is unavailable.

Proposed targets are a console API p95 under 300 ms for a 24-hour view and a 5-second refresh interval for the live overview. Validate these on representative data and deployment hardware. Measure gateway latency separately from provider time and retain the existing 50 ms gateway overhead target as an open goal.

Preserve accounting correctness during concurrent requests and route publication. Test interrupted streams, fallback attempts, missing usage and process restarts. Track storage growth and the effect of analytics writes on chat latency.

## 16. Acceptance and test plan

- Verify time filters, empty windows, timezones and chart totals against seeded request events.
- Verify provider health becomes Unknown when there is insufficient data and reflects the configured degradation rule.
- Compare budget totals with ledger summaries, including pending reservations and overages.
- Publish and restore route revisions while requests are in flight. Confirm stale revisions produce a conflict.
- Exercise streaming, stop, interrupted responses and non-streaming playground requests across supported adapters.
- Check keyboard navigation, narrow layouts and loading, empty, stale and error states.
- Run integration tests with Redis and representative providers when configured. Measure local and deployment-level latency separately.

## 17. Delivery plan

Phase 1 establishes the event schema, route repository, console API contracts and seeded test data. Confirm accounting and request identifiers before building historical views.

Phase 2 delivers Overview, Analytics, Providers and Budgets with interval filters and data freshness. Validate totals against the ledger and review performance on a representative dataset.

Phase 3 delivers route drafts, validation, publication and revision history. Add concurrency and restart tests before enabling publication in the console.

Phase 4 upgrades the playground with streaming and local history. Complete browser tests, documentation, deployment validation and the release checklist.

## 18. Open decisions

- Confirm the default analytics retention period and maximum custom time window.
- Agree on minimum sample counts and degradation thresholds for provider health.
- Decide whether route renaming preserves an alias redirect or requires consumers to migrate.
- Confirm which generation options each configured model supports.
- Select the representative dataset and hardware for performance acceptance.

## 19. Release criteria

All five v2 capabilities must pass their acceptance checks. Reconcile sample usage with ledger records, demonstrate route revision recovery and verify a complete streaming session. Record live integration results and measured latency before promoting the release.

The current project remains a local evaluation candidate. Console v2 is a proposed scope and requires implementation and validation.

## 20. Implementation touchpoints

Extend gateway.py with a console API router and service layer. Keep the chat endpoint compatible. Instrument the request lifecycle in telemetry.py and dispatch attempts in gateway.py. Persist normalized events after completion and mark interrupted streams explicitly.

Extend ledger.py for budget summaries and pending reservations. Reuse pricing.py for configured price interpretation and quotas.py for request quota behavior. Use stream_usage.py to reconcile final streaming usage where available. Keep the existing metrics and trace exporters.

Split web/app.js into view modules for Overview, Analytics, Providers, Budgets, Routes and Playground. Reuse the current visual language in web/style.css. Introduce a shared API client for loading, cancellation, error handling and refresh.

The current console_state.py holds a short in-memory activity list. Replace its historical role with a persistent event repository while retaining a bounded recent view for fast refresh.

## 21. Interface examples

The following examples describe proposed response fields. Names and values are illustrative.

```json
{
  "window": {
    "start": "2026-12-01T10:00:00Z",
    "end": "2026-12-01T11:00:00Z",
    "timezone": "UTC"
  },
  "generated_at": "2026-12-01T11:00:02Z",
  "coverage": "complete",
  "requests": 120,
  "fallbacks": 4,
  "tokens": {"input": 18000, "output": 6000},
  "cost_usd": null
}
```

An overview response with a null cost indicates that cost data is unavailable. Use an explicit coverage value for partial or retained data. The UI should never convert missing measurements into zero.

```json
{
  "expected_revision": "rev-12",
  "aliases": {
    "general-chat": [
      {"provider": "nvidia", "model": "configured-model"},
      {"provider": "ollama", "model": "local-model"}
    ]
  }
}
```

A successful publication returns the new revision ID and the active definitions. A revision conflict returns the current revision ID so the editor can preserve the draft and offer a comparison. Validation errors identify the affected alias and route position.

## 22. Operational handoff

Provide a migration command or startup migration for the event and revision tables. Document how to import and export routes.json, inspect pending usage and restore a previous route revision.

Ship seeded examples for local evaluation and document which views require historical data. Include a deployment checklist covering database location, retention settings, monitoring configuration and measured performance.

Before release, confirm the expected number of teams, daily requests and retention window. Use those assumptions to size storage and select the acceptance dataset. Record unresolved integration limitations in the release notes.
