"""Versioned Console v2 API."""
import asyncio
import json
import os
import time
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from console_store import ConsoleStore, RevisionConflict, aggregate


class RouteSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    model: str = Field(min_length=1, max_length=200)
    stream_usage: bool | None = None


class Draft(BaseModel):
    expected_revision: str = ""
    aliases: dict[str, list[RouteSpec]]
    note: str = Field(default="Route update", max_length=200)


class Restore(BaseModel):
    expected_revision: str


def window(start, end):
    now = time.time()
    def stamp(value, default):
        if value is None:
            return default
        if value.tzinfo is None:
            raise HTTPException(422, "Timestamps must include a timezone")
        return value.timestamp()
    finish = stamp(end, now)
    begin = stamp(start, finish - 3600)
    if begin >= finish or finish - begin > 30 * 86400:
        raise HTTPException(422, "Select a positive window of at most 30 days")
    return begin, finish


def iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


def create_router(get_ledger, get_routes, providers):
    router = APIRouter(prefix="/console/v2")

    def store():
        return ConsoleStore(get_ledger())

    async def rows_for(begin, finish, team=None, alias=None, provider=None, status=None):
        rows, created = await asyncio.to_thread(store().events, begin, finish, team, alias, provider, status)
        if len(rows) > 200000:
            raise HTTPException(413, "Too many events. Narrow the time window or filters.")
        coverage = "complete" if begin >= created and begin >= time.time() - retention() * 86400 else "partial"
        return rows, coverage

    def retention():
        return max(1, min(365, int(os.getenv("PROMPTRELAY_CONSOLE_RETENTION_DAYS", "30"))))

    def envelope(begin, finish, coverage):
        return {"window": {"start": iso(begin), "end": iso(finish), "timezone": "UTC"},
                "generated_at": iso(time.time()), "coverage": coverage}

    @router.get("/overview")
    async def overview(start: datetime | None = None, end: datetime | None = None,
                       team: str | None = None, alias: str | None = None,
                       provider: str | None = None):
        begin, finish = window(start, end)
        rows, coverage = await rows_for(begin, finish, team, alias, provider)
        return {**envelope(begin, finish, coverage), **aggregate(rows)}

    @router.get("/analytics")
    async def analytics(start: datetime | None = None, end: datetime | None = None,
                        bucket_seconds: int = 300, team: str | None = None,
                        alias: str | None = None, provider: str | None = None):
        begin, finish = window(start, end)
        if bucket_seconds not in (60, 300, 3600, 86400) or (finish - begin) / bucket_seconds > 1500:
            raise HTTPException(422, "Choose a supported bucket size with at most 1500 buckets")
        rows, coverage = await rows_for(begin, finish, team, alias, provider)
        buckets = defaultdict(list)
        for row in rows:
            buckets[int((row["started"] - begin) // bucket_seconds)].append(row)
        series = [{"start": iso(begin + i * bucket_seconds), **aggregate(buckets[i])}
                  for i in range(int((finish - begin - .000001) // bucket_seconds) + 1)]
        return {**envelope(begin, finish, coverage), "bucket_seconds": bucket_seconds, "series": series}

    @router.get("/requests")
    async def requests(start: datetime | None = None, end: datetime | None = None,
                       team: str | None = None, alias: str | None = None,
                       provider: str | None = None, status: int | None = None,
                       cursor: int = Query(default=0, ge=0), limit: int = Query(default=25, ge=1, le=100)):
        begin, finish = window(start, end)
        rows, coverage = await rows_for(begin, finish, team, alias, provider, status)
        selected = rows[cursor:cursor + limit]
        return {**envelope(begin, finish, coverage), "items": selected,
                "next_cursor": cursor + limit if cursor + limit < len(rows) else None}

    @router.get("/providers")
    async def provider_health(start: datetime | None = None, end: datetime | None = None):
        begin, finish = window(start, end)
        attempts = await asyncio.to_thread(store().attempts, begin, finish)
        if len(attempts) > 600000:
            raise HTTPException(413, "Too many attempts. Narrow the time window.")
        configured = {r["provider"] for chain in get_routes().values() for r in chain}
        grouped = defaultdict(list)
        for attempt in attempts:
            grouped[attempt["provider"]].append(attempt)
        items = []
        for name in sorted(configured | set(grouped)):
            samples = grouped[name]
            successes = sum(200 <= a["status"] < 400 for a in samples)
            rate = successes / len(samples) if samples else None
            from console_store import percentile
            aliases = [alias for alias, chain in get_routes().items() if any(r["provider"] == name for r in chain)]
            items.append({"provider": name, "configured": name in configured, "attempts": len(samples),
                "success_rate": rate, "p95_ms": percentile([a["duration"] for a in samples], .95),
                "state": "Unknown" if len(samples) < 5 else "Healthy" if rate >= .95 else "Degraded",
                "last_status": samples[0]["status"] if samples else None, "aliases": aliases,
                "recent_attempts": [{k: a[k] for k in ("model", "status", "duration", "started")}
                                    for a in samples[:10]]})
        return {"window": {"start": iso(begin), "end": iso(finish)}, "items": items,
                "minimum_samples": 5, "healthy_threshold": .95}

    @router.get("/budgets")
    async def budgets(period: str | None = None):
        period = period or datetime.now(timezone.utc).strftime("%Y-%m")
        try:
            datetime.strptime(period, "%Y-%m")
        except ValueError:
            raise HTTPException(422, "Period must be YYYY-MM")
        config = {}
        path = os.getenv("PROMPTRELAY_BUDGETS")
        if path:
            try:
                with open(path, encoding="utf-8") as file:
                    config = json.load(file)
            except (OSError, ValueError):
                raise HTTPException(503, "Budget configuration unavailable")
        def read():
            with closing(get_ledger().connect()) as db:
                db.row_factory = __import__("sqlite3").Row
                tokens = {r["team"]: dict(r) for r in db.execute("""SELECT team,
                    SUM(COALESCE(actual,reserved)) AS total,
                    SUM(CASE WHEN state != 'reconciled' THEN reserved ELSE 0 END) AS pending
                    FROM usage WHERE period=? GROUP BY team""", (period,))}
                costs = {r["team"]: dict(r) for r in db.execute("""SELECT team,
                    SUM(COALESCE(actual,reserved)) AS total,
                    SUM(CASE WHEN state != 'reconciled' THEN reserved ELSE 0 END) AS pending
                    FROM costs WHERE period=? GROUP BY team""", (period,))}
                pending = [dict(r) for r in db.execute("""SELECT id,team,reserved,state,'tokens' AS kind
                    FROM usage WHERE period=? AND state!='reconciled' UNION ALL
                    SELECT id,team,reserved,state,'micro_usd' AS kind FROM costs
                    WHERE period=? AND state!='reconciled'""", (period, period))]
            return tokens, costs, pending
        tokens, costs, pending = await asyncio.to_thread(read)
        teams = set(tokens) | set(costs) | set(config.get("teams", {}))
        items = []
        for team in sorted(teams):
            limit = config.get("teams", {}).get(team, config.get("default_usd"))
            from pricing import amount
            limit_micro = int(amount(limit) * 1000000) if limit is not None else None
            token_limit = int(os.getenv("PROMPTRELAY_TOKEN_LIMIT", "100000"))
            used = tokens.get(team, {}).get("total", 0)
            spent = costs.get(team, {}).get("total", 0) if path else None
            items.append({"team": team, "token_limit": token_limit, "tokens_committed": used,
                "tokens_pending": tokens.get(team, {}).get("pending", 0),
                "cost_limit_micro_usd": limit_micro, "cost_committed_micro_usd": spent,
                "cost_pending_micro_usd": costs.get(team, {}).get("pending", 0) if path else None})
        return {"period": period, "timezone": "UTC", "cost_enabled": bool(path),
                "items": items, "pending": pending}

    @router.get("/budgets/{team}")
    async def budget_detail(team: str, period: str | None = None):
        summary = await budgets(period)
        period = summary["period"]
        start = datetime.strptime(period, "%Y-%m").replace(tzinfo=timezone.utc)
        end = (start.replace(year=start.year + 1, month=1) if start.month == 12
               else start.replace(month=start.month + 1))
        rows, coverage = await rows_for(start.timestamp(), end.timestamp(), team=team)
        daily, providers_used = defaultdict(list), defaultdict(list)
        for row in rows:
            daily[datetime.fromtimestamp(row["started"], timezone.utc).strftime("%Y-%m-%d")].append(row)
            providers_used[row["provider"] or "unknown"].append(row)
        return {"period": period, "timezone": "UTC", "coverage": coverage,
                "team": next((item for item in summary["items"] if item["team"] == team), None),
                "pending": [p for p in summary["pending"] if p["team"] == team],
                "daily": [{"day": day, **aggregate(group)} for day, group in sorted(daily.items())],
                "providers": [{"provider": name, **aggregate(group)} for name, group in providers_used.items()]}

    def validate(aliases):
        errors = []
        if not aliases:
            errors.append("At least one alias is required")
        for alias, chain in aliases.items():
            if not alias.strip() or len(alias) > 100:
                errors.append("Aliases must contain 1 to 100 characters")
            if not 1 <= len(chain) <= 3:
                errors.append(f"{alias} requires 1 to 3 routes")
            seen = set()
            for route in chain:
                key = (route["provider"], route["model"])
                if key[0] not in providers:
                    errors.append(f"{alias} has an unknown provider")
                if key in seen:
                    errors.append(f"{alias} contains a duplicate route")
                seen.add(key)
        path = os.getenv("PROMPTRELAY_BUDGETS")
        if path:
            try:
                with open(path, encoding="utf-8") as file:
                    prices = json.load(file)["prices"]
                for alias, chain in aliases.items():
                    for route in chain:
                        key = route["provider"] + "/" + route["model"]
                        if key not in prices:
                            errors.append(f"{alias} is missing a price for {key}")
            except (OSError, ValueError, KeyError):
                errors.append("Budget configuration unavailable")
        return errors

    def definitions(draft):
        return {alias: [r.model_dump(exclude_none=True) for r in chain]
                for alias, chain in draft.aliases.items()}

    @router.get("/routes")
    async def routes():
        return await asyncio.to_thread(store().current, get_routes)

    @router.post("/routes/validate")
    async def validate_routes(draft: Draft):
        errors = validate(definitions(draft))
        return {"valid": not errors, "errors": errors}

    async def publish(expected, aliases, note):
        errors = validate(aliases)
        if errors:
            raise HTTPException(422, {"errors": errors})
        baseline = get_routes()
        try:
            return await asyncio.to_thread(store().publish, expected, aliases, baseline, note)
        except RevisionConflict as exc:
            raise HTTPException(409, {"current_revision": exc.current})

    @router.put("/routes")
    async def publish_routes(draft: Draft):
        return await publish(draft.expected_revision, definitions(draft), draft.note)

    @router.get("/routes/revisions")
    async def revisions():
        return await asyncio.to_thread(store().revisions)

    @router.post("/routes/revisions/{revision}/restore")
    async def restore(revision: str, body: Restore):
        aliases = await asyncio.to_thread(store().revision, revision)
        if aliases is None:
            raise HTTPException(404, "Revision not found")
        return await publish(body.expected_revision, aliases, f"Restore {revision}")

    return router
