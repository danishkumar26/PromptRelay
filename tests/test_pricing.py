import json
import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from ledger import BudgetExceeded, Ledger
from pricing import actual_cost, amount, cost, load_budget


def test_gateway_enforces_money_budget(tmp_path, monkeypatch):
    import httpx
    import gateway
    config = tmp_path / "budgets.json"
    config.write_text(json.dumps({"teams": {"demo": "0.0001"}, "prices": {
        "ollama/test": {"input_per_million_usd": "1", "output_per_million_usd": "2"}}}))
    monkeypatch.setenv("PROMPTRELAY_BUDGETS", str(config))
    monkeypatch.setattr(gateway, "ledger", Ledger(tmp_path / "usage.db"))
    monkeypatch.setattr(gateway, "load_routes", lambda: {"demo": [{"provider": "ollama", "model": "test"}]})
    calls = []
    def provider(request):
        calls.append(request)
        return httpx.Response(200, json={"choices": [], "usage": {
            "prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5}})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as upstream:
            gateway.app.state.client = upstream
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),
                                         base_url="http://test") as client:
                body = {"model": "demo", "messages": [{"role": "user", "content": "Hi"}],
                        "max_tokens": 20}
                first = await client.post("/v1/chat/completions", json=body)
                body["max_tokens"] = 100
                second = await client.post("/v1/chat/completions", json=body)
                return first.status_code, second.status_code
    assert asyncio.run(run()) == (200, 429)
    assert len(calls) == 1


def test_cost_rounding_and_fallback():
    rates = [(Decimal("1.25"), Decimal("2.5")), (Decimal("0"), Decimal("0"))]
    assert cost(rates[0], 1, 1) == 4
    pricing = (100, rates, [50, 0])
    assert actual_cost(pricing, [0, 1], {"prompt_tokens": 3, "completion_tokens": 4}) == 50
    assert actual_cost(pricing, [0], None) is None
    assert actual_cost(pricing, [0], {"prompt_tokens": 2, "completion_tokens": 1}) == 5


def test_budget_config(tmp_path, monkeypatch):
    path = tmp_path / "budgets.json"
    path.write_text(json.dumps({"teams": {"demo": "0.01"}, "prices": {
        "ollama/test": {"input_per_million_usd": "1", "output_per_million_usd": "2"}}}))
    monkeypatch.setenv("PROMPTRELAY_BUDGETS", str(path))
    limit, _, estimates = load_budget("demo", [{"provider": "ollama", "model": "test"}], 10, 20)
    assert limit == 10000
    assert estimates == [50]
    with pytest.raises(ValueError):
        load_budget("unknown", [{"provider": "ollama", "model": "test"}], 10, 20)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-1", "invalid"])
def test_invalid_prices(value):
    with pytest.raises(ValueError):
        amount(value)


def test_cost_reservation_and_reconciliation(tmp_path):
    ledger = Ledger(tmp_path / "usage.db")
    request = ledger.reserve_cost("demo", 80, 100)
    with pytest.raises(BudgetExceeded):
        ledger.reserve_cost("demo", 21, 100)
    ledger.settle_cost(request, None)
    assert ledger.pending_costs()[0][0] == request
    ledger.settle_cost(request, 30)
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    assert ledger.cost_summary("demo", period) == {"micro_usd": 30, "pending_requests": 0}
    ledger.reserve_cost("demo", 70, 100)
