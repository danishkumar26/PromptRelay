"""Persistent console events and route revisions."""
import json
import math
import time
from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS console_events (
            id TEXT PRIMARY KEY, started REAL NOT NULL, team TEXT, alias TEXT,
            provider TEXT, status INTEGER, duration REAL, stream INTEGER,
            input_tokens INTEGER, output_tokens INTEGER, cost INTEGER,
            interrupted INTEGER NOT NULL, fallbacks INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS console_events_time ON console_events(started);
        CREATE INDEX IF NOT EXISTS console_events_team_time ON console_events(team, started);
        CREATE TABLE IF NOT EXISTS console_attempts (
            request_id TEXT, position INTEGER, provider TEXT, model TEXT,
            status INTEGER, duration REAL, PRIMARY KEY(request_id, position)
        );
        CREATE TABLE IF NOT EXISTS route_revisions (
            seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, parent TEXT,
            created REAL, config TEXT, note TEXT
        );
        CREATE TABLE IF NOT EXISTS console_meta (key TEXT PRIMARY KEY, value TEXT);
    """)
    db.execute("INSERT OR IGNORE INTO console_meta VALUES ('created', ?)", (str(time.time()),))


def insert_event(db, event):
    db.execute("""INSERT OR REPLACE INTO console_events VALUES
        (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (event["id"], event["started"], event.get("team"), event.get("alias"),
         event.get("provider"), event["status"], event["duration"], int(event.get("stream", False)),
         event.get("input_tokens"), event.get("output_tokens"), event.get("cost"),
         int(event.get("interrupted", False)), max(0, len(event.get("attempts", [])) - 1)))
    for index, attempt in enumerate(event.get("attempts", [])):
        db.execute("INSERT OR REPLACE INTO console_attempts VALUES (?, ?, ?, ?, ?, ?)",
                   (event["id"], index, attempt["provider"], attempt["model"],
                    attempt["status"], attempt["duration"]))


class RevisionConflict(Exception):
    def __init__(self, current):
        self.current = current


class ConsoleStore:
    def __init__(self, ledger):
        self.ledger = ledger

    def current(self, fallback):
        with closing(self.ledger.connect()) as db:
            row = db.execute("SELECT id, config FROM route_revisions ORDER BY seq DESC LIMIT 1").fetchone()
        return {"revision": row[0], "aliases": json.loads(row[1])} if row else {
            "revision": "file", "aliases": fallback()}

    def publish(self, expected, aliases, baseline, note="Route update"):
        with closing(self.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id FROM route_revisions ORDER BY seq DESC LIMIT 1").fetchone()
            current = row[0] if row else "file"
            if expected != current:
                raise RevisionConflict(current)
            if not row:
                db.execute("INSERT INTO route_revisions(id,parent,created,config,note) VALUES (?,?,?,?,?)",
                           ("file", None, time.time(), json.dumps(baseline), "Initial file configuration"))
            revision = str(uuid4())
            db.execute("INSERT INTO route_revisions(id,parent,created,config,note) VALUES (?,?,?,?,?)",
                       (revision, current, time.time(), json.dumps(aliases), note))
        return {"revision": revision, "aliases": aliases}

    def revisions(self):
        with closing(self.ledger.connect()) as db:
            return [{"revision": r[0], "parent": r[1], "created": r[2], "note": r[3]}
                    for r in db.execute("SELECT id,parent,created,note FROM route_revisions ORDER BY seq DESC")]

    def revision(self, revision):
        with closing(self.ledger.connect()) as db:
            row = db.execute("SELECT config FROM route_revisions WHERE id=?", (revision,)).fetchone()
        return json.loads(row[0]) if row else None

    def prune(self, days):
        cutoff = time.time() - days * 86400
        with closing(self.ledger.connect()) as db, db:
            db.execute("DELETE FROM console_attempts WHERE request_id IN (SELECT id FROM console_events WHERE started < ?)", (cutoff,))
            db.execute("DELETE FROM console_events WHERE started < ?", (cutoff,))
            db.execute("INSERT OR REPLACE INTO console_meta VALUES ('pruned_before', ?)", (str(cutoff),))

    def events(self, start, end, team=None, alias=None, provider=None, status=None, limit=200001):
        clauses, values = ["started >= ?", "started < ?"], [start, end]
        for field, value in (("team", team), ("alias", alias), ("provider", provider), ("status", status)):
            if value is not None:
                clauses.append(field + " = ?")
                values.append(value)
        with closing(self.ledger.connect()) as db:
            db.row_factory = __import__("sqlite3").Row
            rows = db.execute("SELECT * FROM console_events WHERE " + " AND ".join(clauses) +
                              " ORDER BY started DESC, id DESC LIMIT ?", (*values, limit)).fetchall()
            meta = dict(db.execute("SELECT key,value FROM console_meta").fetchall())
        return [dict(row) for row in rows], float(meta.get("created", time.time()))

    def attempts(self, start, end):
        with closing(self.ledger.connect()) as db:
            db.row_factory = __import__("sqlite3").Row
            rows = db.execute("""SELECT a.*,e.started FROM console_attempts a JOIN console_events e
                ON e.id=a.request_id WHERE e.started>=? AND e.started<?
                ORDER BY e.started DESC LIMIT 600001""", (start, end)).fetchall()
        return [dict(row) for row in rows]


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(len(ordered) * fraction) - 1)], 2)


def aggregate(rows):
    durations = [row["duration"] for row in rows]
    inputs = [row["input_tokens"] for row in rows if row["input_tokens"] is not None]
    outputs = [row["output_tokens"] for row in rows if row["output_tokens"] is not None]
    costs = [row["cost"] for row in rows if row["cost"] is not None]
    return {"requests": len(rows), "fallbacks": sum(r["fallbacks"] for r in rows),
            "success": sum(200 <= r["status"] < 400 and not r["interrupted"] for r in rows),
            "errors": sum(r["status"] >= 400 or bool(r["interrupted"]) for r in rows),
            "p50_ms": percentile(durations, .5), "p95_ms": percentile(durations, .95),
            "input_tokens": sum(inputs) if inputs else None, "output_tokens": sum(outputs) if outputs else None,
            "cost_micro_usd": sum(costs) if costs else None}
