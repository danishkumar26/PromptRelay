import asyncio

from batch_ledger import TokenBatcher
from ledger import BudgetExceeded, Ledger


def test_batch_reservations_observe_prior_operations(tmp_path):
    ledger = Ledger(tmp_path / "usage.db")
    results = ledger.batch([("reserve", "team", 7, 10), ("reserve", "team", 4, 10),
                            ("reserve", "team", 3, 10)])
    assert isinstance(results[1], BudgetExceeded)
    assert isinstance(results[0], str) and isinstance(results[2], str)
    ledger.close()


def test_concurrent_calls_share_batcher(tmp_path):
    ledger = Ledger(tmp_path / "usage.db")
    async def run():
        batcher = TokenBatcher(ledger, asyncio.get_running_loop())
        results = await asyncio.gather(*(batcher.call("reserve", "team", 1, 5)
                                         for _ in range(8)), return_exceptions=True)
        assert sum(isinstance(item, BudgetExceeded) for item in results) == 3
        await batcher.call("settle", results[0], 0)
        await batcher.call("reserve", "team", 1, 5)
    asyncio.run(run())
    ledger.close()
