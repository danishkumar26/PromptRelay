"""SQLite token accounting for the local gateway prototype."""
import os
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


class BudgetExceeded(Exception):
    pass


class Ledger:
    def __init__(self, path=None):
        self.path = Path(path or os.getenv("PROMPTRELAY_LEDGER", "data/usage.sqlite3"))
        self._init_lock = threading.Lock()
        self._initialized = False
        self._anchor = None

    def connect(self):
        if not self._initialized:
            with self._init_lock:
                if not self._initialized:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    db = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
                    try:
                        db.execute("PRAGMA journal_mode=WAL")
                        db.execute("""CREATE TABLE IF NOT EXISTS usage (
                            id TEXT PRIMARY KEY, team TEXT NOT NULL, period TEXT NOT NULL,
                            reserved INTEGER NOT NULL, actual INTEGER, state TEXT NOT NULL
                        )""")
                        db.execute("""CREATE TABLE IF NOT EXISTS costs (
                            id TEXT PRIMARY KEY, team TEXT NOT NULL, period TEXT NOT NULL,
                            reserved INTEGER NOT NULL, actual INTEGER, state TEXT NOT NULL
                        )""")
                        db.execute("CREATE INDEX IF NOT EXISTS usage_team_period ON usage(team, period)")
                        db.execute("CREATE INDEX IF NOT EXISTS costs_team_period ON costs(team, period)")
                        from console_store import initialize
                        initialize(db)
                        db.commit()
                    except BaseException:
                        db.close()
                        raise
                    # Keep the WAL open while this ledger is in use. Closing the
                    # final connection after every write triggers checkpoints.
                    self._anchor = db
                    self._initialized = True
        db = sqlite3.connect(self.path, timeout=10)
        return db

    def close(self):
        with self._init_lock:
            if self._anchor is not None:
                self._anchor.close()
                self._anchor = None
                self._initialized = False

    def check(self):
        with closing(self.connect()) as db:
            db.execute("SELECT 1 FROM usage LIMIT 1").fetchone()

    def reserve_cost(self, team, micros, limit):
        if micros < 0 or limit < 0:
            raise ValueError("Cost values must be nonnegative")
        period = datetime.now(timezone.utc).strftime("%Y-%m")
        request_id = str(uuid4())
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            used = db.execute("""SELECT COALESCE(SUM(COALESCE(actual, reserved)), 0)
                FROM costs WHERE team=? AND period=?""", (team, period)).fetchone()[0]
            if used + micros > limit:
                raise BudgetExceeded()
            db.execute("INSERT INTO costs VALUES (?, ?, ?, ?, NULL, 'reserved')",
                       (request_id, team, period, micros))
        return request_id

    def settle_cost(self, request_id, actual):
        if actual is not None and actual < 0:
            raise ValueError("Actual cost must be nonnegative")
        state = "reconciled" if actual is not None else "pending"
        with closing(self.connect()) as db, db:
            db.execute("UPDATE costs SET actual=?, state=? WHERE id=? AND state IN ('reserved', 'pending')",
                       (actual, state, request_id))

    def pending_costs(self):
        with closing(self.connect()) as db:
            return db.execute("""SELECT id, team, period, reserved, state FROM costs
                WHERE state != 'reconciled' ORDER BY period, id""").fetchall()

    def cost_summary(self, team, period):
        with closing(self.connect()) as db:
            micros, pending = db.execute("""SELECT COALESCE(SUM(COALESCE(actual, reserved)), 0),
                COALESCE(SUM(CASE WHEN state != 'reconciled' THEN 1 ELSE 0 END), 0)
                FROM costs WHERE team=? AND period=?""", (team, period)).fetchone()
        return {"micro_usd": micros, "pending_requests": pending}

    def reserve(self, team, tokens, limit):
        result = self.batch([("reserve", team, tokens, limit)])[0]
        if isinstance(result, Exception):
            raise result
        return result

    def settle(self, request_id, actual):
        result = self.batch([("settle", request_id, actual)])[0]
        if isinstance(result, Exception):
            raise result

    def batch(self, operations):
        """Apply token operations in order in one durable transaction."""
        results = []
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for op, *args in operations:
                if op == "reserve":
                    team, tokens, limit = args
                    if tokens < 0 or limit < 0:
                        results.append(ValueError("Token values must be nonnegative"))
                        continue
                    period = datetime.now(timezone.utc).strftime("%Y-%m")
                    used = db.execute("""SELECT COALESCE(SUM(COALESCE(actual, reserved)), 0)
                        FROM usage WHERE team=? AND period=?""", (team, period)).fetchone()[0]
                    if used + tokens > limit:
                        results.append(BudgetExceeded())
                        continue
                    request_id = str(uuid4())
                    db.execute("INSERT INTO usage VALUES (?, ?, ?, ?, NULL, 'reserved')",
                               (request_id, team, period, tokens))
                    results.append(request_id)
                elif op == "settle":
                    request_id, actual = args
                    if actual is not None and actual < 0:
                        results.append(ValueError("Actual usage must be nonnegative"))
                        continue
                    state = "reconciled" if actual is not None else "pending"
                    db.execute("UPDATE usage SET actual=?, state=? WHERE id=? AND state IN ('reserved', 'pending')",
                               (actual, state, request_id))
                    results.append(None)
                elif op == "event":
                    from console_store import insert_event
                    insert_event(db, args[0])
                    results.append(None)
                else:
                    raise ValueError("Unknown operation")
        return results

    def pending(self):
        with closing(self.connect()) as db:
            return db.execute("""SELECT id, team, period, reserved, state FROM usage
                WHERE state != 'reconciled' ORDER BY period, id""").fetchall()

    def summary(self, team, period):
        with closing(self.connect()) as db:
            tokens, pending = db.execute("""SELECT COALESCE(SUM(COALESCE(actual, reserved)), 0),
                COALESCE(SUM(CASE WHEN state != 'reconciled' THEN 1 ELSE 0 END), 0)
                FROM usage WHERE team=? AND period=?""", (team, period)).fetchone()
        return {"tokens": tokens, "pending_requests": pending}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Inspect or reconcile local token usage")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("pending")
    reconcile = sub.add_parser("reconcile")
    reconcile.add_argument("request_id")
    reconcile.add_argument("tokens", type=int)
    sub.add_parser("pending-costs")
    cost = sub.add_parser("reconcile-cost")
    cost.add_argument("request_id")
    cost.add_argument("micro_usd", type=int)
    args = parser.parse_args()
    ledger = Ledger()
    if args.command == "pending":
        for row in ledger.pending():
            print(*row, sep="\t")
    elif args.command == "reconcile":
        ledger.settle(args.request_id, args.tokens)
    elif args.command == "pending-costs":
        for row in ledger.pending_costs():
            print(*row, sep="\t")
    else:
        ledger.settle_cost(args.request_id, args.micro_usd)
