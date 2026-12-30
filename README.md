# PromptRelay

An early FastAPI gateway for text chat across OpenAI, Anthropic, NVIDIA and Ollama. The included demo route tries NVIDIA first and Ollama second.

Current candidate version is `0.1.0rc1`. See `RELEASE.md` for release status and `benchmarks/README.md` for local performance measurements.

## Run locally

Use Python 3.11 or newer. Create a virtual environment and install `requirements.txt`. Set `NVIDIA_API_KEY` in the environment to use the demo primary. Start Ollama with the configured model if you want to exercise fallback. Other providers use `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`.

From this directory run `python -m uvicorn gateway:app --reload`.

Send a POST to `/v1/chat/completions` with this JSON

```json
{"model":"demo","messages":[{"role":"user","content":"Hello"}]}
```

Edit `routes.json` to define aliases and ordered provider/model pairs. Set `PROMPTRELAY_ROUTES` to use a different file. The gateway tries at most three routes on transient errors. Streaming is available for OpenAI-compatible routes. Anthropic streaming is not implemented.

## Usage controls

The optional `X-Team` header selects an accounting bucket and defaults to `demo`. The request bucket defaults to process-local storage. Set `PROMPTRELAY_REDIS_URL` to share request quotas across gateway processes using Redis. The bucket holds 60 requests and refills at one request per second. Requests receive a service-unavailable response if the shared quota service cannot be reached.

Monthly token reservations and reported usage persist in SQLite at `data/usage.sqlite3`. Set `PROMPTRELAY_LEDGER` to change the path and `PROMPTRELAY_TOKEN_LIMIT` to change the monthly allowance (default 100000).

The estimate uses input byte length plus the requested output token limit. Reported usage replaces the estimate when available. Streaming responses reconcile after the stream completes if a usage event and `[DONE]` are received. Interrupted streams, missing usage and failed requests retain their reservation pending reconciliation. Actual usage can exceed the estimate.

OpenAI streaming requests ask for usage by default. For other compatible routes, set `"stream_usage": true` in the route only if the selected provider and model accept the `stream_options` parameter. The gateway forwards stream bytes unchanged.

Run `python ledger.py pending` to list unresolved reservations. After checking provider usage, run `python ledger.py reconcile REQUEST_ID TOKENS` to record the actual count. The SQLite file supports processes sharing a local filesystem. Distributed deployments need a shared accounting service.

The current implementation does not provide production access controls. Run locally for evaluation.

## Optional monetary budgets

Copy `budgets.example.json` to a local configuration file, replace the illustrative prices with your actual rates, and set `PROMPTRELAY_BUDGETS` to its path. Without this variable, monetary budgeting is disabled. Define a monthly USD limit for each team in `teams` or an optional `default_usd`. Each route needs a matching `provider/model` price entry with input and output prices per million tokens.

The gateway reserves estimated costs for up to three possible attempts. On success it uses reported token counts for the final attempt and retains estimates for earlier attempts. Completed streams with usage events follow the same accounting. Missing usage, interrupted streams and failures leave the reservation pending. Estimates can differ from provider invoices, and actual charges can exceed a reservation.

Run `python ledger.py pending-costs` to list unresolved cost reservations. After checking provider records, use `python ledger.py reconcile-cost REQUEST_ID MICRO_USD` to record the amount. One USD equals 1,000,000 micro-USD. Costs are stored separately from token usage in the same SQLite database.
## Tests

Run `python -m pytest -q` from this directory. Tests use local fixtures and do not require provider credentials.

GitHub Actions runs the test suite with Redis and checks the Compose stack on pushes and pull requests.

Optional live tests use `PROMPTRELAY_TEST_REDIS_URL` for Redis. Provider tests use `PROMPTRELAY_TEST_NVIDIA_MODEL`, `PROMPTRELAY_TEST_OPENAI_MODEL`, `PROMPTRELAY_TEST_ANTHROPIC_MODEL` or `PROMPTRELAY_TEST_OLLAMA_MODEL`. Hosted providers also require their corresponding API key environment variable. Configured provider tests make real, potentially billable requests.

## Operations

The gateway exposes `/health` for process liveness, `/ready` for ledger and configured Redis availability, and `/metrics` for Prometheus. Readiness does not call model providers.

Run `docker compose up --build` for the local gateway, Redis, Prometheus, Grafana and Jaeger stack. Open Grafana at http://localhost:3000, Prometheus at http://localhost:9090 and Jaeger at http://localhost:16686. Send a chat request to generate metrics and traces. The provisioned Grafana dashboard is named PromptRelay Overview.

Set `NVIDIA_API_KEY` in the environment for the demo primary. The Compose example expects Ollama on the host and uses `OLLAMA_BASE_URL` for its endpoint. Jaeger stores traces in memory in this local setup. Stop the stack with `docker compose down`.

Set `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` to an OTLP HTTP traces endpoint to export spans outside Compose. Request spans cover the response lifetime. Provider spans cover dispatch through response headers. Metrics report request outcomes, duration, provider attempts, fallbacks, reported tokens and reconciled estimated cost.

## Current limitations

The Compose stack is intended for local evaluation. Provider calls, Redis integration and the container stack require live validation in your environment. The total request deadline is approximate because HTTP client timeouts apply per I/O operation.

NVIDIA endpoint reference: https://docs.api.nvidia.com/nim/reference/llm-apis

