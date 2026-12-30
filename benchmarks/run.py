"""Local gateway benchmark using a simulated provider and a temporary ledger."""
import argparse
import asyncio
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
import gateway
import telemetry
from ledger import Ledger
from quotas import MemoryQuota
from version import VERSION


def provider(request):
    body = json.loads(request.content)
    if body["model"] == "unavailable":
        return httpx.Response(503)
    usage = {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6}
    if body["stream"]:
        stream = ('data: {"choices":[{"delta":{"content":"Hi"}}]}\n\n'
                  'data: ' + json.dumps({"usage": usage}) + '\n\n'
                  'data: [DONE]\n\n')
        return httpx.Response(200, content=stream.encode(), headers={"content-type": "text/event-stream"})
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Hi"}}],
                                     "usage": usage})


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, int(len(ordered) * fraction + 0.999999) - 1)]


async def run(count, concurrency, mode):
    routes = [{"provider": "ollama", "model": "available"}]
    if mode == "fallback":
        routes.insert(0, {"provider": "ollama", "model": "unavailable"})
    gateway.load_routes = lambda: {"bench": routes}
    gateway.quota = MemoryQuota()
    semaphore = asyncio.Semaphore(concurrency)
    latencies, statuses = [], {}
    run_id = str(uuid4())
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as upstream:
        gateway.app.state.client = upstream
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),
                                     base_url="http://benchmark") as client:
            async def request(index):
                async with semaphore:
                    start = time.perf_counter()
                    try:
                        response = await client.post("/v1/chat/completions",
                            headers={"X-Team": f"{run_id}-{index // 40}"},
                            json={"model": "bench", "messages": [{"role": "user", "content": "Hello"}],
                                  "max_tokens": 32, "stream": mode == "stream"})
                        status = str(response.status_code)
                    except httpx.HTTPError:
                        status = "transport_error"
                    latencies.append((time.perf_counter() - start) * 1000)
                    statuses[status] = statuses.get(status, 0) + 1
            start = time.perf_counter()
            await asyncio.gather(*(request(i) for i in range(count)))
            elapsed = time.perf_counter() - start
    with closing(gateway.ledger.connect()) as db:
        rows, tokens, pending = db.execute("""SELECT COUNT(*), COALESCE(SUM(actual), 0),
            COALESCE(SUM(CASE WHEN state != 'reconciled' THEN 1 ELSE 0 END), 0)
            FROM usage WHERE team LIKE ?""", (run_id + "-%",)).fetchone()
    accounting_ok = rows == count and tokens == count * 6 and pending == 0
    return {"version": VERSION, "python": platform.python_version(), "platform": platform.platform(),
            "mode": mode, "requests": count, "concurrency": concurrency,
            "elapsed_seconds": round(elapsed, 3), "requests_per_second": round(count / elapsed, 2),
            "latency_ms": {"mean": round(statistics.mean(latencies), 2),
                           "p50": round(percentile(latencies, .50), 2),
                           "p95": round(percentile(latencies, .95), 2),
                           "p99": round(percentile(latencies, .99), 2)},
            "statuses": statuses, "accounting": {"rows": rows, "tokens": tokens,
                "pending": pending, "ok": accounting_ok}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--requests", type=int, default=500)
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--mode", choices=["primary", "fallback", "stream"], default="primary")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.requests < 1 or args.concurrency < 1:
        parser.error("requests and concurrency must be positive")
    # Keep the benchmark independent of local provider, budget and trace settings.
    for key in ("PROMPTRELAY_BUDGETS", "PROMPTRELAY_REDIS_URL",
                "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "OLLAMA_BASE_URL"):
        os.environ.pop(key, None)
    os.environ["PROMPTRELAY_TOKEN_LIMIT"] = "100000"
    with tempfile.TemporaryDirectory() as directory:
        gateway.ledger = Ledger(Path(directory) / "usage.db")
        telemetry.configure_tracing()
        try:
            result = asyncio.run(run(args.requests, args.concurrency, args.mode))
        finally:
            telemetry.shutdown_tracing()
            gateway.ledger.close()
    text = json.dumps(result, indent=2)
    print(text)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    return 0 if result["statuses"].get("200", 0) == args.requests and result["accounting"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
