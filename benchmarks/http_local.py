"""Run a local HTTP benchmark with a separate gateway and mock provider."""
import argparse
import asyncio
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(url, process):
    for _ in range(120):
        if process.poll() is not None:
            raise RuntimeError("Local benchmark process exited")
        try:
            if httpx.get(url, timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(.25)
    raise RuntimeError("Local benchmark process did not become ready")


async def measure(url, count, concurrency, mode):
    semaphore = asyncio.Semaphore(concurrency)
    latencies, statuses = [], {}
    async with httpx.AsyncClient(limits=httpx.Limits(max_connections=concurrency),
                                 timeout=60) as client:
        async def request(index):
            async with semaphore:
                start = time.perf_counter()
                try:
                    response = await client.post(url + "/v1/chat/completions",
                        headers={"X-Team": f"bench-{index // 40}"},
                        json={"model": mode, "messages": [{"role": "user", "content": "Hello"}],
                              "max_tokens": 32, "stream": mode == "stream"})
                    status = str(response.status_code)
                except httpx.HTTPError:
                    status = "transport_error"
                latencies.append((time.perf_counter() - start) * 1000)
                statuses[status] = statuses.get(status, 0) + 1
        start = time.perf_counter()
        await asyncio.gather(*(request(i) for i in range(count)))
        elapsed = time.perf_counter() - start
    latencies.sort()
    def percentile(p):
        return round(latencies[max(0, int(len(latencies) * p + .999999) - 1)], 2)
    return {"mode": mode, "requests": count, "concurrency": concurrency,
            "requests_per_second": round(count / elapsed, 2),
            "p95_ms": percentile(.95), "p99_ms": percentile(.99), "statuses": statuses}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--requests", type=int, default=500)
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--mode", choices=["primary", "fallback", "stream"], default="primary")
    args = parser.parse_args()
    if args.requests < 1 or args.concurrency < 1:
        parser.error("requests and concurrency must be positive")
    processes = []
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        provider_port, gateway_port = free_port(), free_port()
        while gateway_port == provider_port:
            gateway_port = free_port()
        routes = {mode: [{"provider": "ollama", "model": "available"}]
                  for mode in ("primary", "fallback", "stream")}
        routes["fallback"].insert(0, {"provider": "ollama", "model": "unavailable"})
        (path / "routes.json").write_text(json.dumps(routes), encoding="utf-8")
        env = os.environ.copy()
        for key in ("PROMPTRELAY_BUDGETS", "PROMPTRELAY_REDIS_URL",
                    "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"):
            env.pop(key, None)
        env.update(PROMPTRELAY_ROUTES=str(path / "routes.json"),
                   PROMPTRELAY_LEDGER=str(path / "usage.db"), PROMPTRELAY_TOKEN_LIMIT="100000",
                   OLLAMA_BASE_URL=f"http://127.0.0.1:{provider_port}/v1")
        def launch(module, port):
            options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
            proc = subprocess.Popen([sys.executable, "-m", "uvicorn", module, "--host", "127.0.0.1",
                                     "--port", str(port), "--log-level", "error"],
                                    cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, **options)
            processes.append(proc)
            return proc
        try:
            provider = launch("benchmarks.mock_provider:app", provider_port)
            # The provider has no readiness endpoint, so wait for its OpenAPI document.
            wait_for(f"http://127.0.0.1:{provider_port}/openapi.json", provider)
            gateway = launch("gateway:app", gateway_port)
            base = f"http://127.0.0.1:{gateway_port}"
            wait_for(base + "/ready", gateway)
            result = asyncio.run(measure(base, args.requests, args.concurrency, args.mode))
            with closing(sqlite3.connect(path / "usage.db")) as db:
                rows, tokens, pending = db.execute("""SELECT COUNT(*), COALESCE(SUM(actual),0),
                    COALESCE(SUM(CASE WHEN state != 'reconciled' THEN 1 ELSE 0 END),0)
                    FROM usage""").fetchone()
            result["accounting"] = {"rows": rows, "tokens": tokens, "pending": pending,
                                    "ok": rows == args.requests and tokens == 6 * args.requests and pending == 0}
            print(json.dumps(result, indent=2))
            return 0 if result["statuses"].get("200") == args.requests and result["accounting"]["ok"] else 1
        finally:
            for proc in reversed(processes):
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


if __name__ == "__main__":
    sys.exit(main())
