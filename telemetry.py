"""Operational metrics and optional OpenTelemetry traces."""
import os
import time
from uuid import uuid4

from opentelemetry import trace
from opentelemetry.propagate import extract
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.resources import Resource
from prometheus_client import Counter, Histogram
from console_state import record

REQUESTS = Counter("promptrelay_requests", "Completed gateway requests", ["status"])
LATENCY = Histogram("promptrelay_request_seconds", "Gateway request duration",
                    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60))
ATTEMPTS = Counter("promptrelay_provider_attempts", "Provider dispatch attempts", ["provider"])
FALLBACKS = Counter("promptrelay_fallbacks", "Fallback dispatch attempts")
TOKENS = Counter("promptrelay_tokens", "Reported tokens", ["kind"])
COST = Counter("promptrelay_cost_micro_usd", "Reconciled estimated cost in micro USD")


def counter_total(counter):
    return sum(sample.value for metric in counter.collect() for sample in metric.samples
               if sample.name.endswith("_total"))


def summary():
    return {"requests": int(counter_total(REQUESTS)), "fallbacks": int(counter_total(FALLBACKS)),
            "tokens": int(counter_total(TOKENS)), "cost_usd": counter_total(COST) / 1_000_000}
tracer = trace.get_tracer("promptrelay")
provider = None


def configure_tracing():
    global provider, tracer
    if provider is not None:
        return
    provider = TracerProvider(resource=Resource.create({"service.name": "promptrelay"}))
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    tracer = provider.get_tracer("promptrelay")


def shutdown_tracing():
    global provider
    if provider is not None:
        provider.shutdown()
        provider = None


class RequestTelemetry:
    def __init__(self, app, on_complete=None):
        self.app = app
        self.on_complete = on_complete

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/v1/chat/completions":
            return await self.app(scope, receive, send)
        start = time.monotonic()
        started = time.time()
        state = scope.setdefault("state", {})
        state["request_id"] = str(uuid4())
        status = 500
        interrupted = False
        async def observed_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"] = list(message.get("headers", [])) + [
                    (b"x-request-id", state["request_id"].encode())]
                if state.get("provider"):
                    message["headers"].append((b"x-promptrelay-provider", state["provider"].encode()))
            await send(message)
        headers = {k.decode("latin1"): v.decode("latin1") for k, v in scope["headers"]}
        with tracer.start_as_current_span("chat.request", context=extract(headers)):
            try:
                await self.app(scope, receive, observed_send)
            except BaseException:
                interrupted = True
                raise
            finally:
                duration = time.monotonic() - start
                REQUESTS.labels(str(status)).inc()
                LATENCY.observe(duration)
                record(state.get("alias"), state.get("provider"), status, duration)
                if self.on_complete:
                    import asyncio
                    import logging
                    event = {**state, "id": state["request_id"], "started": started,
                             "status": status, "duration": round(duration * 1000, 3),
                             "interrupted": interrupted}
                    try:
                        await asyncio.shield(self.on_complete(event))
                    except Exception:
                        logging.getLogger(__name__).exception("Console event write failed")
