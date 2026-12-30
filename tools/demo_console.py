"""Run the console with isolated, simulated provider traffic for screenshots."""
import asyncio
import json
import os
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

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
                {"provider": "anthropic", "model": "claude-3-5-haiku-latest"},
                {"provider": "ollama", "model": "llama3.2"}],
            "fast-chat": [{"provider": "openai", "model": "gpt-4o-mini"}],
            "local-chat": [{"provider": "ollama", "model": "llama3.2"}],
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
        gateway.load_routes = lambda: routes
        calls = 0

        async def provider(request):
            nonlocal calls
            calls += 1
            body = json.loads(request.content)
            await asyncio.sleep(0.02 + (calls % 4) * 0.01)
            if body["model"].startswith("nvidia/") and calls % 5 == 0:
                return httpx.Response(503)
            a, b = 180 + (calls * 17) % 250, 100 + (calls * 13) % 280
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
                                alias = "fast-chat" if i % 7 == 0 else "local-chat" if i % 11 == 0 else "general-chat"
                                response = await client.post("/v1/chat/completions",
                                    headers={"X-Team": f"demo-{i // 20}"},
                                    json={"model": alias, "messages": [{"role": "user", "content": "Demo"}]})
                                response.raise_for_status()
                        await asyncio.gather(*(seed(i) for i in range(24)))
                    yield

        gateway.app.router.lifespan_context = demo_lifespan
        uvicorn.run(gateway.app, host="127.0.0.1", port=8765, log_level="info")


if __name__ == "__main__":
    main()
