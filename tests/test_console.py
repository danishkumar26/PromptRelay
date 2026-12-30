from fastapi.testclient import TestClient

import gateway
from ledger import Ledger


def test_console_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(gateway, "ledger", Ledger(tmp_path / "usage.db"))
    monkeypatch.setattr(gateway, "load_routes", lambda: {
        "demo": [{"provider": "ollama", "model": "example"}]})
    with TestClient(gateway.app) as client:
        assert client.get("/").url.path == "/ui/"
        assert "PromptRelay Console" in client.get("/ui/").text
        assert client.get("/ui/style.css").status_code == 200
        assert client.get("/console/routes").json() == [
            {"alias": "demo", "routes": [{"provider": "ollama", "model": "example"}]}]
        summary = client.get("/console/summary").json()
        assert "requests" in summary and "activity" in summary
