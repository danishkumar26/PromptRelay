"""Run the console with isolated, simulated provider traffic for screenshots."""
import asyncio
import json
import math
import os
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        os.environ["PROMPTRELAY_LEDGER"] = str(root / "usage.db")
        os.environ["PROMPTRELAY_DEMO_MODE"] = "1"
        os.environ.pop("PROMPTRELAY_REDIS_URL", None)
        os.environ.pop("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", None)
        for key in ("NVIDIA_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
            os.environ[key] = "local-demo"
        routes = {
            "general-chat": [
                {"provider": "nvidia", "model": "nvidia/llama-3.3-nemotron-super-49b-v1"},
                {"provider": "openai", "model": "gpt-4o-mini"},
                {"provider": "ollama", "model": "llama3.2"}],
            "fast-chat": [{"provider": "openai", "model": "gpt-4o-mini"}],
            "local-chat": [{"provider": "ollama", "model": "llama3.2"}],
            "reasoning-chat": [{"provider": "anthropic", "model": "claude-3-5-haiku-latest"}],
        }
        prices = {r["provider"] + "/" + r["model"]: {
            "input_per_million_usd": "3", "output_per_million_usd": "12"}
            for chain in routes.values() for r in chain}
        config = root / "budgets.json"
        config.write_text(json.dumps({"default_usd": "100", "teams": {}, "prices": prices}))
        os.environ["PROMPTRELAY_BUDGETS"] = str(config)

        import httpx
        import uvicorn
        import gateway
        from console_store import ConsoleStore
        gateway.load_routes = lambda: ConsoleStore(gateway.ledger).current(lambda: routes)["aliases"]

        def seed_history():
            from console_store import insert_event
            now = time.time()
            providers = [("nvidia", "nvidia/llama-3.3-nemotron-super-49b-v1"),
                         ("openai", "gpt-4o-mini"), ("anthropic", "claude-3-5-haiku-latest"),
                         ("ollama", "llama3.2")]
            with closing(gateway.ledger.connect()) as db, db:
                for minute in range(59, 0, -1):
                    count = 3 + int(2 * (1 + math.sin(minute / 4)))
                    for j in range(count):
                        started = now - minute * 60 - j
                        request_id = str(uuid4())
                        provider, model = providers[(minute + j) % len(providers)]
                        team = "demo-" + str(j % 3)
                        period = datetime.fromtimestamp(started, timezone.utc).strftime("%Y-%m")
                        a, b = 200 + minute * 2, 90 + j * 25
                        cost = a * 3 + b * 12
                        duration = round(95 + 35 * math.sin(minute / 5) + j * 8, 1)
                        insert_event(db, {"id": request_id, "started": started, "team": team,
                            "alias": "reasoning-chat" if provider == "anthropic" else "general-chat",
                            "provider": provider, "status": 200,
                            "duration": duration, "stream": j % 2, "input_tokens": a,
                            "output_tokens": b, "cost": cost, "interrupted": False,
                            "attempts": [{"provider": provider, "model": model, "status": 200,
                                          "duration": duration}]})
                        db.execute("INSERT INTO usage VALUES (?,?,?,?,?,'reconciled')",
                                   (request_id, team, period, a + b, a + b))
                        db.execute("INSERT INTO costs VALUES (?,?,?,?,?,'reconciled')",
                                   (request_id, team, period, cost, cost))
        calls = 0

        async def provider(request):
            nonlocal calls
            calls += 1
            body = json.loads(request.content)
            await asyncio.sleep(0.02 + (calls % 4) * 0.01)
            if body["model"].startswith("nvidia/") and calls % 5 == 0:
                return httpx.Response(503)
            a, b = 180 + (calls * 17) % 250, 100 + (calls * 13) % 280
            if body.get("stream"):
                usage = {"prompt_tokens": a, "completion_tokens": b, "total_tokens": a + b}
                stream = ('data: {"choices":[{"delta":{"content":"Demo response"}}]}\n\n'
                          + "data: " + json.dumps({"usage": usage}) + "\n\ndata: [DONE]\n\n")
                return httpx.Response(200, content=stream.encode(),
                                      headers={"content-type": "text/event-stream"})
            if request.url.path.endswith("/messages"):
                return httpx.Response(200, json={"content": [{"type": "text", "text": "Demo response"}],
                    "usage": {"input_tokens": a, "output_tokens": b}})
            return httpx.Response(200, json={"choices": [{"message": {"role": "assistant",
                "content": "Demo response"}}], "usage": {"prompt_tokens": a,
                "completion_tokens": b, "total_tokens": a + b}})

        @asynccontextmanager
        async def demo_lifespan(app):
            async with gateway.lifespan(app):
                async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as upstream:
                    app.state.client = upstream
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                                 base_url="http://demo") as client:
                        semaphore = asyncio.Semaphore(3)
                        async def seed(i):
                            async with semaphore:
                                alias = ("reasoning-chat" if i % 13 == 0 else "fast-chat" if i % 7 == 0
                                         else "local-chat" if i % 11 == 0 else "general-chat")
                                response = await client.post("/v1/chat/completions",
                                    headers={"X-Team": f"demo-{i // 20}"},
                                    json={"model": alias, "messages": [{"role": "user", "content": "Demo"}]})
                                response.raise_for_status()
                        await asyncio.gather(*(seed(i) for i in range(24)))
                    await asyncio.to_thread(seed_history)
                    yield

        gateway.app.router.lifespan_context = demo_lifespan
        uvicorn.run(gateway.app, host="127.0.0.1", port=8765, log_level="info")


if __name__ == "__main__":
    main()
