import os

from fastapi.testclient import TestClient
from gateway import app, Chat, request_parts, anthropic_result


def test_health():
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}


def test_unknown_alias():
    with TestClient(app) as client:
        result = client.post("/v1/chat/completions", json={
            "model": "missing", "messages": [{"role": "user", "content": "Hello"}]})
        assert result.status_code == 404


def test_nvidia_request(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "example")
    chat = Chat(model="demo", messages=[{"role": "user", "content": "Hello"}])
    url, headers, body = request_parts({"provider": "nvidia", "model": "test-model"}, chat)
    assert url == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert body["model"] == "test-model"
    assert headers["Authorization"] == "Bearer example"


def test_anthropic_conversion():
    result = anthropic_result({"id": "1", "content": [{"type": "text", "text": "Hi"}],
                               "usage": {"input_tokens": 2, "output_tokens": 1}}, "demo")
    assert result["choices"][0]["message"]["content"] == "Hi"
    assert result["usage"]["total_tokens"] == 3
