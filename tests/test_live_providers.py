"""Opt-in provider checks. Configured checks make real, potentially billable calls."""
import asyncio
import os

import httpx
import pytest

from gateway import Chat, anthropic_result, request_parts


@pytest.mark.parametrize("provider,key", [
    ("nvidia", "NVIDIA_API_KEY"),
    ("openai", "OPENAI_API_KEY"),
    ("anthropic", "ANTHROPIC_API_KEY"),
    ("ollama", None),
])
def test_live_provider(provider, key):
    model = os.getenv(f"PROMPTRELAY_TEST_{provider.upper()}_MODEL")
    if not model or (key and not os.getenv(key)):
        pytest.skip(f"Live {provider} model or credentials not configured")
    async def run():
        chat = Chat(model="test", messages=[{"role": "user", "content": "Say hello."}], max_tokens=16)
        url, headers, body = request_parts({"provider": provider, "model": model}, chat)
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(url, headers=headers, json=body)
            response.raise_for_status()
            data = response.json()
            if provider == "anthropic":
                data = anthropic_result(data, "test")
            assert data["choices"]
    asyncio.run(run())
