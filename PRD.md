# PromptRelay - LLM Gateway PRD

Product requirements   /   Draft for review   /   30 December 2026

## 1. Product overview

PromptRelay is the project name for a shared gateway that routes large language model (LLM) requests across providers. Teams use one endpoint while the gateway applies team budgets, rate limits and fallback routing. The initial audience is internal AI application teams and platform operators.

The brief identifies OpenAI, Anthropic, NVIDIA and Ollama as providers. The scope and targets below are proposals for an initial release and require stakeholder validation.

## 2. Naming options

- PromptRelay — selected name. It signals prompt forwarding.

- Alternative name: ModelHarbor — a memorable home for multiple models.

- Alternative name: RelayForge.

- Alternative name: RoutePilot — emphasizes routing control.

Names are creative suggestions. Trademark and domain availability have not been checked.

## 3. Problem and goals

Teams integrating directly with model providers must duplicate retry and spending logic. A shared gateway should reduce integration effort and make usage visible across teams.

- Provide a consistent chat-completions interface for supported text models.

- Keep eligible requests available during a primary-provider failure where an approved fallback exists.

- Give teams predictable usage limits and operators clear service metrics.

## 4. Users and scope

Application developers integrate the endpoint and inspect response metadata. Team leads track spend against budgets. Platform operators configure routes and monitor service health.

MVP includes text chat, streaming and non-streaming responses, four provider adapters, team budgets, rate limits, fallback and dashboards. Embeddings, image generation, autonomous agents, billing invoicing and a self-service portal are outside the initial scope.

## 5. Functional requirements

- FR1 — Accept a model alias and chat messages. Return normalized text, usage when available, and the selected model alias. Reject unsupported capabilities with a documented error.

- FR2 — Resolve each alias to a primary and ordered eligible fallbacks. Operators can update routing configuration without application changes.

- FR3 — Retry only transient failures within a total deadline. Respect provider retry timing and bound attempts. Once streamed output has reached the client, report interruption without switching providers.

- FR4 — Apply per-team request and token limits using a Redis token bucket. Return a rate-limit response with retry timing when capacity is exhausted.

- FR5 — Track estimated spend by team and billing period. Reserve estimated cost before dispatch, reconcile reported usage afterward and reject requests exceeding the configured budget. Flag unknown usage for reconciliation.

- FR6 — Record request duration, outcome, provider, fallback count and token usage where available. Show team spend and service health in Grafana.

## 6. Routing and failure behavior

The gateway resolves the alias, checks limits and budget, then dispatches to the primary provider. On a retryable timeout, capacity error or transient provider failure, it may try the next eligible route within the deadline. Invalid requests and policy rejections end the attempt. If all routes fail, return a normalized service error with a request ID.

Fallback models may differ in behavior and price. Route configuration must define compatible capabilities and cost ceilings. Disable fallback when no suitable route exists.

## 7. Architecture and interfaces

Proposed stack is Python with FastAPI, Redis for shared counters, OpenTelemetry for traces and metrics, Prometheus for metrics collection and Grafana for dashboards. Go remains an alternative if load tests justify the additional implementation work.

Expose POST /v1/chat/completions for application traffic and health and readiness endpoints for operations. Use provider adapters to normalize requests, streaming events, usage and errors. Maintain a durable usage ledger for budget reconciliation.

## 8. Success measures

Proposed pilot targets are 99.9% monthly gateway availability, under 50 ms p95 gateway overhead excluding provider time, and 95% successful fallback in controlled tests where an eligible secondary is healthy. Validate targets against pilot traffic and define the measurement window before launch.

Track budget overruns, rate-limit decisions, provider error rates, fallback frequency and reconciliation differences. Compare estimated spend with provider usage reports during the pilot.

## 9. Acceptance and rollout

- Demonstrate equivalent supported requests against each of the four provider adapters using fixtures and a controlled integration environment.

- Simulate primary failure, exhausted fallback, deadline expiry and interrupted streaming. Verify the documented response in each case.

- Run concurrent requests against shared limits and budgets. Verify bounded reservations and reconciliation after partial failures.

- Confirm dashboards show latency, errors, usage and fallback events. Load test against the proposed overhead target.

Roll out to one pilot team, review usage and reliability, then expand in stages. Pause expansion if budget accounting or fallback behavior fails acceptance.

## 10. Open decisions

- Choose the initial model aliases, provider regions and compatible fallback pairs.

- Set budget periods, token estimation rules and treatment of missing usage.

- Confirm traffic forecasts, latency objectives and operational ownership.

Cybersecurity work is outside this document’s scope. A qualified security owner should define the security workstream separately before production deployment.

## Implementation progress

The prototype persists monthly token reservations and usage in SQLite.

Optional monthly USD budgets are now available using configured per-model prices. The prototype reserves estimated costs across possible fallback attempts and supports manual reconciliation.

Redis-backed request quotas are available as an optional shared mode. Completed OpenAI-style streams reconcile token and cost usage when the provider supplies a usage event and completion marker. Live provider and Redis validation remain outstanding.

The gateway now exposes readiness and Prometheus metrics, with optional OpenTelemetry trace export. A local Compose stack includes Prometheus, Grafana and Jaeger. Live stack validation remains outstanding.

The release candidate includes a simulated-provider benchmark and local performance results. The initial concurrent run remains above the proposed p95 overhead target. Live integration and deployment validation remain outstanding.

Token accounting writes are now batched into SQLite transactions. Local simulated benchmarks showed lower tail latency, with the 50 ms target still open. A hosted validation workflow covers Redis and Compose smoke tests.
