import asyncio
import json
from datetime import datetime, timezone

import httpx

import gateway
from ledger import Ledger
from quotas import MemoryQuota, RedisQuota
from stream_usage import StreamUsage


def test_sse_split_and_crlf():
    observer = StreamUsage()
    for chunk in [b'data: {"choices": []}\r', b'\n\r\ndata: {"usage":',
                  b'{"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5}}\n\n',
                  b'data: [DONE]\n\n']:
        observer.feed(chunk)
    assert observer.final_usage()["total_tokens"] == 5


def test_incomplete_or_large_stream_stays_pending():
    observer = StreamUsage(max_event_bytes=10)
    observer.feed(b"data: too large for buffer\n\n")
    assert observer.final_usage() is None
    observer = StreamUsage()
    observer.feed(b'data: {"usage":{"total_tokens":5}}\n\n')
    assert observer.final_usage() is None


def test_stream_reconciles_after_completion(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path / "usage.db")
    monkeypatch.setattr(gateway, "ledger", ledger)
    monkeypatch.setattr(gateway, "quota", MemoryQuota())
    config = tmp_path / "budgets.json"
    config.write_text(json.dumps({"teams": {"demo": "1"}, "prices": {
        "ollama/test": {"input_per_million_usd": "1", "output_per_million_usd": "2"}}}))
    monkeypatch.setenv("PROMPTRELAY_BUDGETS", str(config))
    monkeypatch.setattr(gateway, "load_routes", lambda: {"demo": [{"provider": "ollama", "model": "test"}]})
    stream = (b'data: {"choices":[{"delta":{"content":"Hi"}}]}\n\n'
              b'data: {"usage":{"prompt_tokens":2,"completion_tokens":3,"total_tokens":5}}\n\n'
              b'data: [DONE]\n\n')
    def provider(request):
        return httpx.Response(200, content=stream, headers={"content-type": "text/event-stream"})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as upstream:
            gateway.app.state.client = upstream
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),
                                         base_url="http://test") as client:
                response = await client.post("/v1/chat/completions", json={
                    "model": "demo", "messages": [{"role": "user", "content": "Hi"}], "stream": True})
                assert response.content == stream
    asyncio.run(run())
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    assert ledger.summary("demo", period) == {"tokens": 5, "pending_requests": 0}
    assert ledger.cost_summary("demo", period) == {"micro_usd": 8, "pending_requests": 0}


def test_redis_quota_uses_shared_key():
    class FakeRedis:
        def __init__(self):
            self.calls = []
        async def eval(self, script, count, key):
            self.calls.append((count, key))
            return 1
    client = FakeRedis()
    async def run():
        assert await RedisQuota(client).consume("team")
        assert await RedisQuota(client).consume("team")
    asyncio.run(run())
    assert client.calls == [(1, "promptrelay:quota:team")] * 2
