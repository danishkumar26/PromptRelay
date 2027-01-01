"""PromptRelay text chat gateway."""
import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import redis.asyncio as redis
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, ConfigDict, Field
from redis.exceptions import RedisError
from ledger import BudgetExceeded, Ledger
from pricing import actual_cost, load_budget
from quotas import MemoryQuota, RedisQuota
from stream_usage import StreamUsage
from batch_ledger import TokenBatcher
import telemetry
from version import VERSION
from console_state import recent
from console_store import ConsoleStore
from console_api import create_router


class Message(BaseModel):
    role: str
    content: str


class Chat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str
    messages: list[Message] = Field(min_length=1)
    max_tokens: int = Field(default=512, ge=1, le=8192)
    stream: bool = False
    temperature: float = Field(default=0.7, ge=0, le=2)


PROVIDERS = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "nvidia": ("https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY"),
    "anthropic": ("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY"),
    "ollama": ("http://localhost:11434/v1", None),
}
RETRY = {429, 500, 502, 503, 504}
quota = MemoryQuota()
ledger = Ledger()
_batcher = None


async def token_call(operation, *args):
    global _batcher
    loop = asyncio.get_running_loop()
    if _batcher is None or _batcher.ledger is not ledger or _batcher.loop is not loop:
        _batcher = TokenBatcher(ledger, loop)
    return await _batcher.call(operation, *args)


async def admit(team, chat):
    try:
        allowed = await quota.consume(team)
    except RedisError:
        raise HTTPException(503, "Request quota service unavailable")
    if not allowed:
        raise HTTPException(429, "Request limit reached", headers={"Retry-After": "1"})


def file_routes():
    return json.loads(Path(os.getenv("PROMPTRELAY_ROUTES", "routes.json")).read_text(encoding="utf-8"))


def load_routes():
    return ConsoleStore(ledger).current(file_routes)["aliases"]


async def record_console_event(event):
    await token_call("event", event)


def request_parts(route, chat):
    provider = route["provider"]
    base, variable = PROVIDERS[provider]
    if provider == "ollama":
        base = os.getenv("OLLAMA_BASE_URL", base).rstrip("/")
    key = os.getenv(variable, "") if variable else ""
    if variable and not key:
        raise ValueError(f"{variable} is not set")
    headers = {}
    body = chat.model_dump()
    body["model"] = route["model"]
    if chat.stream and route.get("stream_usage", provider == "openai"):
        body["stream_options"] = {"include_usage": True}
    if provider == "anthropic":
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
        system = [m["content"] for m in body["messages"] if m["role"] == "system"]
        body["messages"] = [m for m in body["messages"] if m["role"] != "system"]
        if system:
            body["system"] = "\n".join(system)
        return base + "/messages", headers, body
    if key:
        headers["Authorization"] = "Bearer " + key
    return base + "/chat/completions", headers, body


def anthropic_result(data, alias):
    content = "".join(x.get("text", "") for x in data.get("content", []) if x.get("type") == "text")
    usage = data.get("usage") or {}
    a, b = usage.get("input_tokens"), usage.get("output_tokens")
    normalized = ({"prompt_tokens": a, "completion_tokens": b, "total_tokens": a + b}
                  if type(a) is int and type(b) is int else None)
    return {"id": data.get("id"), "object": "chat.completion", "model": alias,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                         "finish_reason": "stop"}],
            "usage": normalized}


@asynccontextmanager
async def lifespan(app):
    global quota
    telemetry.configure_tracing()
    url = os.getenv("PROMPTRELAY_REDIS_URL")
    redis_client = redis.from_url(url) if url else None
    quota = RedisQuota(redis_client) if redis_client else MemoryQuota()
    retention = max(1, min(365, int(os.getenv("PROMPTRELAY_CONSOLE_RETENTION_DAYS", "30"))))
    async def prune_periodically():
        while True:
            await asyncio.sleep(86400)
            await asyncio.to_thread(ConsoleStore(ledger).prune, retention)
    await asyncio.to_thread(ConsoleStore(ledger).prune, retention)
    pruning = asyncio.create_task(prune_periodically())
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            app.state.client = client
            yield
    finally:
        pruning.cancel()
        try:
            await pruning
        except asyncio.CancelledError:
            pass
        if redis_client:
            await redis_client.aclose()
        quota = MemoryQuota()
        await asyncio.to_thread(ledger.close)
        telemetry.shutdown_tracing()


app = FastAPI(title="PromptRelay", version=VERSION, lifespan=lifespan)
app.add_middleware(telemetry.RequestTelemetry, on_complete=record_console_event)
app.mount("/ui", StaticFiles(directory=Path(__file__).parent / "web", html=True), name="console")
app.include_router(create_router(lambda: ledger, lambda: load_routes(), PROVIDERS))


@app.get("/")
async def home():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/ui/")


@app.get("/console/summary")
async def console_summary():
    return {**telemetry.summary(), "activity": recent(), "version": VERSION,
            "demo": os.getenv("PROMPTRELAY_DEMO_MODE") == "1"}


@app.get("/console/routes")
async def console_routes():
    return [{"alias": alias, "routes": [{"provider": r["provider"], "model": r["model"]}
             for r in routes]} for alias, routes in load_routes().items()]


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/ready")
async def ready():
    try:
        await asyncio.to_thread(ledger.check)
        if isinstance(quota, RedisQuota):
            await quota.client.ping()
    except Exception:
        raise HTTPException(503, "Accounting dependencies unavailable")
    return {"status": "ready"}


@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})


@app.post("/v1/chat/completions")
async def completion(chat: Chat, request: Request, x_team: str = Header(default="demo", max_length=100)):
    request.state.alias = chat.model
    request.state.team = x_team
    request.state.stream = chat.stream
    request.state.attempts = []
    routes = (await asyncio.to_thread(load_routes)).get(chat.model)
    if not routes:
        raise HTTPException(404, "Unknown model alias")
    if any(m.role not in {"system", "user", "assistant"} for m in chat.messages):
        raise HTTPException(422, "Unsupported message role")
    if chat.stream and any(r["provider"] == "anthropic" for r in routes):
        raise HTTPException(422, "Anthropic streaming is not supported in this release")
    await admit(x_team, chat)
    input_estimate = sum(len(m.content.encode("utf-8")) for m in chat.messages)
    estimate = input_estimate + chat.max_tokens
    try:
        pricing = load_budget(x_team, routes, input_estimate, chat.max_tokens)
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "Budget configuration unavailable")
    try:
        reservation = await token_call("reserve", x_team, estimate,
                                       int(os.getenv("PROMPTRELAY_TOKEN_LIMIT", "100000")))
    except BudgetExceeded:
        raise HTTPException(429, "Monthly token allowance reached")
    cost_reservation = None
    if pricing is not None:
        try:
            cost_reservation = await asyncio.to_thread(ledger.reserve_cost, x_team,
                                                       sum(pricing[2]), pricing[0])
        except BudgetExceeded:
            await token_call("settle", reservation, 0)
            raise HTTPException(429, "Monthly monetary budget reached")
        except Exception:
            await token_call("settle", reservation, 0)
            raise
    attempts = []
    try:
        result, actual = await dispatch(chat, routes, attempts, request.state.attempts)
        if attempts:
            request.state.provider = routes[attempts[-1]]["provider"]
    except BaseException:
        if request.state.attempts:
            request.state.provider = request.state.attempts[-1]["provider"]
        await asyncio.shield(token_call("settle", reservation, None))
        if cost_reservation:
            await asyncio.shield(asyncio.to_thread(ledger.settle_cost, cost_reservation, None))
        raise
    async def settle(usage):
        total = usage.get("total_tokens") if isinstance(usage, dict) else None
        if type(total) is not int or total < 0:
            total = None
        await token_call("settle", reservation, total)
        if isinstance(usage, dict):
            request.state.input_tokens = usage.get("prompt_tokens") if type(usage.get("prompt_tokens")) is int else None
            request.state.output_tokens = usage.get("completion_tokens") if type(usage.get("completion_tokens")) is int else None
            for kind, field in (("input", "prompt_tokens"), ("output", "completion_tokens")):
                count = usage.get(field)
                if type(count) is int and count >= 0:
                    telemetry.TOKENS.labels(kind).inc(count)
        if cost_reservation:
            amount = actual_cost(pricing, attempts, usage)
            await asyncio.to_thread(ledger.settle_cost, cost_reservation, amount)
            if amount is not None:
                request.state.cost = amount
                telemetry.COST.inc(amount)

    if isinstance(result, StreamingResponse):
        upstream = result.body_iterator
        async def observe():
            observer = StreamUsage()
            complete = False
            try:
                async for chunk in upstream:
                    observer.feed(chunk)
                    yield chunk
                complete = True
            finally:
                await asyncio.shield(settle(observer.final_usage() if complete else None))
        result.body_iterator = observe()
    else:
        await settle(result.get("usage") if isinstance(result, dict) else None)
    return result


async def dispatch(chat, routes, attempts=None, attempt_events=None):
    client = app.state.client
    deadline = time.monotonic() + 30
    for index, route in enumerate(routes[:3]):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            url, headers, body = request_parts(route, chat)
            req = client.build_request("POST", url, headers=headers, json=body, timeout=remaining)
            if attempts is not None:
                attempts.append(index)
            telemetry.ATTEMPTS.labels(route["provider"]).inc()
            if index:
                telemetry.FALLBACKS.inc()
            attempt_event = {"provider": route["provider"], "model": route["model"], "status": 0, "duration": 0}
            if attempt_events is not None:
                attempt_events.append(attempt_event)
            attempt_start = time.monotonic()
            with telemetry.tracer.start_as_current_span("provider.dispatch") as span:
                span.set_attribute("promptrelay.provider", route["provider"])
                span.set_attribute("promptrelay.route_index", index)
                try:
                    response = await client.send(req, stream=chat.stream)
                    attempt_event["status"] = response.status_code
                finally:
                    attempt_event["duration"] = round((time.monotonic() - attempt_start) * 1000, 3)
                span.set_attribute("http.response.status_code", response.status_code)
        except (httpx.TransportError, ValueError):
            continue
        if response.status_code in RETRY:
            await response.aclose()
            continue
        if response.is_error:
            await response.aclose()
            raise HTTPException(502, "Provider rejected the request")
        if chat.stream:
            async def chunks(upstream=response):
                try:
                    async for chunk in upstream.aiter_bytes():
                        yield chunk
                finally:
                    await upstream.aclose()
            return StreamingResponse(chunks(), media_type="text/event-stream"), None
        try:
            data = response.json()
        except ValueError:
            raise HTTPException(502, "Invalid provider response")
        if route["provider"] == "anthropic":
            data = anthropic_result(data, chat.model)
        data["model"] = chat.model
        usage = data.get("usage") or {}
        actual = usage.get("total_tokens")
        return data, actual if isinstance(actual, int) and actual >= 0 else None
    raise HTTPException(503, "No route available")
