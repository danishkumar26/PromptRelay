# PromptRelay

An early FastAPI gateway for text chat across OpenAI, Anthropic, NVIDIA and Ollama. The included demo route tries NVIDIA first and Ollama second.

## Run locally

Use Python 3.11 or newer. Create a virtual environment and install `requirements.txt`. Set `NVIDIA_API_KEY` in the environment to use the demo primary. Start Ollama with the configured model if you want to exercise fallback. Other providers use `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`.

From this directory run `python -m uvicorn gateway:app --reload`.

Send a POST to `/v1/chat/completions` with this JSON

```json
{"model":"demo","messages":[{"role":"user","content":"Hello"}]}
```

Edit `routes.json` to define aliases and ordered provider/model pairs. Set `PROMPTRELAY_ROUTES` to use a different file. The gateway tries at most three routes on transient errors. Streaming is available for OpenAI-compatible routes. Anthropic streaming is not implemented.

## Usage controls

The request bucket is process-local. The optional `X-Team` header selects an accounting bucket and defaults to `demo`. Monthly token reservations and reported usage persist in SQLite at `data/usage.sqlite3`. Set `PROMPTRELAY_LEDGER` to change the path and `PROMPTRELAY_TOKEN_LIMIT` to change the monthly allowance (default 100000).

The estimate uses input byte length plus the requested output token limit. Reported usage replaces the estimate when available. Streaming and failed requests retain their reservation pending reconciliation. Actual usage can exceed the estimate.

Run `python ledger.py pending` to list unresolved reservations. After checking provider usage, run `python ledger.py reconcile REQUEST_ID TOKENS` to record the actual count. The SQLite file supports processes sharing a local filesystem. Distributed deployments need a shared accounting service.

The current implementation does not provide production access controls. Run locally for evaluation.
## Tests

Run `python -m pytest -q` from this directory. Tests use local fixtures and do not require provider credentials.

## Current limitations

The initial slice lacks shared request buckets, monetary cost accounting, full streaming normalization, production observability and deployment configuration. Provider calls require live validation with your chosen models. The total request deadline is approximate because HTTP client timeouts apply per I/O operation.

NVIDIA endpoint reference: https://docs.api.nvidia.com/nim/reference/llm-apis

