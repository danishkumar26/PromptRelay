from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from ledger import BudgetExceeded, Ledger


def test_reserve_reconcile_and_restart(tmp_path):
    path = tmp_path / "usage.db"
    ledger = Ledger(path)
    request_id = ledger.reserve("team", 80, 100)
    ledger.settle(request_id, None)
    restarted = Ledger(path)
    assert restarted.pending()[0][0] == request_id
    restarted.settle(request_id, 20)
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    assert restarted.summary("team", period) == {"tokens": 20, "pending_requests": 0}
    restarted.reserve("team", 80, 100)


def test_concurrent_reservations(tmp_path):
    ledger = Ledger(tmp_path / "usage.db")
    def reserve(_):
        try:
            ledger.reserve("team", 10, 30)
            return True
        except BudgetExceeded:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(reserve, range(12))) == 3
