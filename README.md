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

The prototype tracks a per-team request bucket and a conservative token allowance in memory. The optional `X-Team` header selects an accounting bucket and defaults to `demo`. Allowances reset on process restart and are not shared across workers. The allowance is an estimate and is not a monetary budget. The current implementation does not provide production access controls or durable accounting. Run locally for evaluation.

## Tests

Run `python -m pytest -q` from this directory. Tests use local fixtures and do not require provider credentials.

## Current limitations

The initial slice lacks Redis-backed shared limits, durable cost reconciliation, full streaming normalization, production observability and deployment configuration. Provider calls require live validation with your chosen models. The total request deadline is approximate because HTTP client timeouts apply per I/O operation.

NVIDIA endpoint reference: https://docs.api.nvidia.com/nim/reference/llm-apis
