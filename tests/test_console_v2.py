from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

import gateway
from ledger import Ledger


def test_history_budgets_and_route_revisions(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path / "usage.db")
    monkeypatch.setattr(gateway, "ledger", ledger)
    monkeypatch.setattr(gateway, "file_routes", lambda: {"demo": [{"provider": "ollama", "model": "first"}]})
    monkeypatch.delenv("PROMPTRELAY_BUDGETS", raising=False)
    monkeypatch.delenv("PROMPTRELAY_REDIS_URL", raising=False)
    seen = []
    def provider(request):
        import json
        seen.append(json.loads(request.content)["model"])
        return httpx.Response(200, json={"choices": [{"message": {"content": "Hi"}}],
            "usage": {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5}})
    with TestClient(gateway.app) as client:
        upstream = httpx.AsyncClient(transport=httpx.MockTransport(provider))
        gateway.app.state.client = upstream
        body = {"model": "demo", "messages": [{"role": "user", "content": "Hello"}]}
        for _ in range(5):
            response = client.post("/v1/chat/completions", json=body, headers={"X-Team": "team"})
            assert response.status_code == 200 and response.headers["x-request-id"]
        end = datetime.now(timezone.utc) + timedelta(seconds=1)
        start = end - timedelta(hours=1)
        query = {"start": start.isoformat(), "end": end.isoformat()}
        overview = client.get("/console/v2/overview", params=query).json()
        assert overview["requests"] == 5 and overview["input_tokens"] == 10
        series = client.get("/console/v2/analytics", params={**query, "bucket_seconds": 300}).json()
        assert sum(row["requests"] for row in series["series"]) == 5
        page = client.get("/console/v2/requests", params={**query, "limit": 2}).json()
        assert len(page["items"]) == 2 and page["next_cursor"] == 2
        providers = client.get("/console/v2/providers", params=query).json()
        assert providers["items"][0]["state"] == "Healthy"
        budgets = client.get("/console/v2/budgets").json()
        assert budgets["items"][0]["tokens_committed"] == 25
        detail = client.get("/console/v2/budgets/team").json()
        assert detail["daily"][0]["requests"] == 5
        aliases = {"demo": [{"provider": "ollama", "model": "second"}]}
        draft = {"expected_revision": "file", "aliases": aliases}
        assert client.post("/console/v2/routes/validate", json=draft).json()["valid"]
        published = client.put("/console/v2/routes", json=draft)
        assert published.status_code == 200
        revision = published.json()["revision"]
        assert client.put("/console/v2/routes", json=draft).status_code == 409
        assert client.post("/v1/chat/completions", json=body).status_code == 200
        assert seen[-1] == "second"
        restored = client.post("/console/v2/routes/revisions/file/restore",
                               json={"expected_revision": revision})
        assert restored.status_code == 200
        assert client.get("/console/v2/routes").json()["aliases"]["demo"][0]["model"] == "first"
        client.portal.call(upstream.aclose)


def test_validation_and_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(gateway, "ledger", Ledger(tmp_path / "usage.db"))
    monkeypatch.delenv("PROMPTRELAY_BUDGETS", raising=False)
    with TestClient(gateway.app) as client:
        invalid = {"aliases": {"demo": [{"provider": "unknown", "model": "x"}]}}
        assert not client.post("/console/v2/routes/validate", json=invalid).json()["valid"]
        assert client.put("/console/v2/routes", json=invalid).status_code == 422
        assert client.get("/console/v2/analytics", params={"bucket_seconds": 7}).status_code == 422
        assert client.get("/console/v2/overview", params={"start": "2026-01-01T00:00:00"}).status_code == 422
