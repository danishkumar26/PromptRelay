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

    def connect(self):
        if not self._initialized:
            with self._init_lock:
                if not self._initialized:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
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
                    self._initialized = True
        db = sqlite3.connect(self.path, timeout=10)
        return db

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
        if tokens < 0 or limit < 0:
            raise ValueError("Token values must be nonnegative")
        period = datetime.now(timezone.utc).strftime("%Y-%m")
        request_id = str(uuid4())
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            used = db.execute("""SELECT COALESCE(SUM(COALESCE(actual, reserved)), 0)
                FROM usage WHERE team=? AND period=?""", (team, period)).fetchone()[0]
            if used + tokens > limit:
                raise BudgetExceeded()
            db.execute("INSERT INTO usage VALUES (?, ?, ?, ?, NULL, 'reserved')",
                       (request_id, team, period, tokens))
        return request_id

    def settle(self, request_id, actual):
        if actual is not None and actual < 0:
            raise ValueError("Actual usage must be nonnegative")
        state = "reconciled" if actual is not None else "pending"
        with closing(self.connect()) as db, db:
            db.execute("UPDATE usage SET actual=?, state=? WHERE id=? AND state IN ('reserved', 'pending')",
                       (actual, state, request_id))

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
