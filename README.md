<div align="center">
  <img src="web/logo.svg" width="72" height="72" alt="PromptRelay logo">
  <h1>PromptRelay</h1>
  <p><strong>One gateway for model routing, fallback and usage accounting.</strong></p>
  <p>
    <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
    <img src="https://img.shields.io/badge/FastAPI-Gateway-009688?logo=fastapi&logoColor=white" alt="FastAPI">
    <img src="https://img.shields.io/badge/Release-0.1.0rc1-7255e8" alt="Release candidate 0.1.0rc1">
  </p>
  <p><a href="#console">Console</a> · <a href="#quick-start">Quick start</a> · <a href="#architecture">Architecture</a> · <a href="#operations">Operations</a> · <a href="#development">Development</a></p>
</div>

## Console

![PromptRelay Console v2 showing gateway metrics, trend charts and recent activity](docs/console.png)

Console v2 adds historical analytics, provider health, monthly budgets, a route editor and a streaming playground. The screenshot uses simulated provider traffic. See [Console v2 guide](CONSOLE_V2_GUIDE.md) for setup, data behavior and API details.

## What it does

| Capability | Current support |
| --- | --- |
| Providers | NVIDIA, OpenAI, Anthropic and Ollama |
| Routing | Ordered fallback on transient failures |
| Usage | Monthly token allowances and optional USD budgets |
| Quotas | Local request buckets or shared Redis buckets |
| Streaming | OpenAI-compatible streams with usage reconciliation when reported |
| Operations | Prometheus metrics, OpenTelemetry traces, Grafana and Jaeger |

## Quick start

Use Python 3.11 or newer from the project directory.

```sh
python -m venv .venv
# Activate the virtual environment for your shell
python -m pip install -r requirements.txt
python -m uvicorn gateway:app --reload
```

Open **http://localhost:8000/ui/** for the console or **http://localhost:8000/docs** for the API reference.

The included `demo` alias tries NVIDIA first and Ollama second. Set `NVIDIA_API_KEY` for the hosted primary and run the configured Ollama model for fallback. Other hosted adapters read `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` from the environment. Edit `routes.json` to change aliases and provider order.

Example request body for `POST /v1/chat/completions`

```json
{
  "model": "demo",
  "messages": [{"role": "user", "content": "Hello"}],
  "max_tokens": 128
}
```

To explore the console without provider credentials, run `python tools/demo_console.py` and open **http://127.0.0.1:8765/ui/**. This mode uses isolated, simulated requests and a temporary ledger.

## Architecture

```mermaid
flowchart LR
    A[Application or console] --> G[PromptRelay gateway]
    G --> Q[Request quotas]
    G --> L[Usage ledger]
    G --> R[Ordered routes]
    R --> N[NVIDIA]
    R --> O[OpenAI]
    R --> C[Anthropic]
    R --> M[Ollama]
    P[Prometheus] -->|scrapes| G
    P --> V[Grafana]
    G --> J[Jaeger via OTLP]
```

The gateway reserves usage before dispatch. Reported usage reconciles reservations after completion. Missing usage and interrupted streams remain pending for review.

## Usage and configuration

- `PROMPTRELAY_ROUTES` selects a route configuration file.
- `PROMPTRELAY_REDIS_URL` enables shared request quotas.
- `PROMPTRELAY_LEDGER` selects the SQLite ledger path.
- `PROMPTRELAY_TOKEN_LIMIT` sets the monthly token allowance.
- `PROMPTRELAY_BUDGETS` enables monthly USD budgets using a configuration based on `budgets.example.json`. Replace its illustrative prices with your actual rates.
- `X-Team` selects the accounting bucket and defaults to `demo`.

Use `python ledger.py pending` and `python ledger.py pending-costs` to inspect unresolved reservations. The README examples and model prices are for local evaluation. See `RELEASE.md` for current validation results and limitations.

## Operations

Start the local stack with

```sh
docker compose up --build
```

| Service | Local address |
| --- | --- |
| Console | http://localhost:8000/ui/ |
| Readiness | http://localhost:8000/ready |
| Metrics | http://localhost:8000/metrics |
| Grafana | http://localhost:3000 |
| Prometheus | http://localhost:9090 |
| Jaeger | http://localhost:16686 |

The Compose example expects Ollama on the host. Set `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` to export traces outside the local stack. Grafana provisions the PromptRelay Overview dashboard.

## Development

```sh
python -m pytest -q
python benchmarks/run.py --requests 500 --concurrency 16 --mode fallback
python benchmarks/http_local.py --requests 1000 --concurrency 16 --mode stream
```

Live integration tests are opt-in and may incur provider charges. See the test configuration in `tests/test_live_providers.py` and `tests/test_operations.py`. The GitHub Actions validation workflow includes Redis and Compose checks.

## Project status

PromptRelay is at **0.1.0rc1** for local evaluation. Live deployment validation and the proposed 50 ms p95 target remain open. Anthropic streaming and distributed ledger storage are future work.

See [PRD.md](PRD.md), [RELEASE.md](RELEASE.md) and [CHANGELOG.md](CHANGELOG.md) for scope and progress.
