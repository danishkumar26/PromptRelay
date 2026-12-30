import asyncio

import httpx
from gateway import Chat, app, dispatch


def test_transient_failure_uses_fallback(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "example")
    seen = []
    def respond(request):
        seen.append(request.url.host)
        if len(seen) == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"choices": [], "usage": {"total_tokens": 12}})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            app.state.client = client
            chat = Chat(model="demo", messages=[{"role": "user", "content": "Hello"}])
            return await dispatch(chat, [{"provider": "nvidia", "model": "a"},
                                         {"provider": "ollama", "model": "b"}])
    result, usage = asyncio.run(run())
    assert seen == ["integrate.api.nvidia.com", "localhost"]
    assert result["model"] == "demo"
    assert usage == 12
