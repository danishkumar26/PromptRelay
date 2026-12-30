"""Optional monthly USD budgets. Amounts in the ledger are integer micro-USD."""
import json
import os
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
from pathlib import Path


def amount(value):
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Invalid price") from exc
    if not result.is_finite() or result < 0:
        raise ValueError("Prices must be finite and nonnegative")
    return result


def load_budget(team, routes, input_estimate, max_output):
    """Return None when disabled, otherwise limit and per-route reservations."""
    path = os.getenv("PROMPTRELAY_BUDGETS")
    if not path:
        return None
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    limit = config["teams"].get(team, config.get("default_usd"))
    if limit is None:
        raise ValueError("No budget configured for team")
    limit = int((amount(limit) * 1000000).to_integral_value(rounding=ROUND_FLOOR))
    prices = []
    for route in routes[:3]:
        key = route["provider"] + "/" + route["model"]
        rate = config["prices"][key]
        prices.append((amount(rate["input_per_million_usd"]),
                       amount(rate["output_per_million_usd"])))
    estimates = [cost(rate, input_estimate, max_output) for rate in prices]
    return limit, prices, estimates


def cost(rate, input_tokens, output_tokens):
    # USD per million tokens equals micro-USD per token.
    value = rate[0] * input_tokens + rate[1] * output_tokens
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def actual_cost(pricing, attempts, usage):
    """Keep full estimates for earlier attempts whose usage is unknown."""
    _, prices, estimates = pricing
    if not attempts or not isinstance(usage, dict):
        return None
    a, b = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if type(a) is not int or type(b) is not int or a < 0 or b < 0:
        return None
    last = attempts[-1]
    return sum(estimates[i] for i in attempts[:-1]) + cost(prices[last], a, b)
