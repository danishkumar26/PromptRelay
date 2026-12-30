import asyncio
import os
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

import gateway
from ledger import Ledger
from quotas import RedisQuota


def test_readiness_and_metrics(tmp_path, monkeypatch):
    monkeypatch.setattr(gateway, "ledger", Ledger(tmp_path / "usage.db"))
    monkeypatch.delenv("PROMPTRELAY_REDIS_URL", raising=False)
    with TestClient(gateway.app) as client:
        assert client.get("/ready").json() == {"status": "ready"}
        assert "promptrelay_requests" in client.get("/metrics").text
        assert client.post("/v1/chat/completions", json={
            "model": "missing", "messages": [{"role": "user", "content": "Hi"}]}).status_code == 404
        assert 'promptrelay_requests_total{status="404"}' in client.get("/metrics").text


def test_readiness_dependency_failure(monkeypatch):
    class BrokenLedger:
        def check(self):
            raise OSError("unavailable")
    monkeypatch.setattr(gateway, "ledger", BrokenLedger())
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),
                                     base_url="http://test") as client:
            return await client.get("/ready")
    assert asyncio.run(run()).status_code == 503


def test_request_trace_is_recorded(monkeypatch):
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    import telemetry
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(telemetry, "tracer", provider.get_tracer("test"))
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),
                                     base_url="http://test") as client:
            await client.post("/v1/chat/completions", json={
                "model": "missing", "messages": [{"role": "user", "content": "Hi"}]})
    asyncio.run(run())
    assert exporter.get_finished_spans()[0].name == "chat.request"
    provider.shutdown()


@pytest.mark.skipif(not os.getenv("PROMPTRELAY_TEST_REDIS_URL"), reason="Live Redis not configured")
def test_live_redis_quota():
    import redis.asyncio as redis
    async def run():
        url = os.environ["PROMPTRELAY_TEST_REDIS_URL"]
        first, second = redis.from_url(url), redis.from_url(url)
        team = "test-" + str(uuid4())
        try:
            assert await RedisQuota(first).consume(team)
            assert await RedisQuota(second).consume(team)
            assert int(float(await first.hget("promptrelay:quota:" + team, "tokens"))) < 60
        finally:
            await first.aclose()
            await second.aclose()
    asyncio.run(run())


