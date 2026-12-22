"""SQLite store for proposals and review decisions.

Each proposal has a stable key built from what it would change. Once a key is
approved or rejected it is never queued again, so daily re-runs are safe.
If the data changes so a pending proposal is no longer produced, it is marked
'stale' instead of being applied blindly.
"""
import json
import sqlite3
from datetime import datetime, timezone

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals (
    key         TEXT PRIMARY KEY,
    type        TEXT NOT NULL,
    title       TEXT NOT NULL,
    account_id  TEXT,
    location    TEXT,
    payload     TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending|approved|rejected|failed|stale
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL,
    decided_at  TEXT,
    reviewer_note TEXT,
    result      TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ran_at TEXT, locations INTEGER, accounts INTEGER,
    produced INTEGER, new_pending INTEGER, skipped_decided INTEGER
);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path=DB_PATH):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def save_run(db, proposals, n_locations, n_accounts):
    """Insert new proposals, refresh pending ones, skip decided ones."""
    t = now()
    keys = {p["key"] for p in proposals}
    new = skipped = 0
    for p in proposals:
        row = db.execute("SELECT status FROM proposals WHERE key=?", (p["key"],)).fetchone()
        if row is None:
            db.execute(
                "INSERT INTO proposals (key,type,title,account_id,location,payload,first_seen,last_seen) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (p["key"], p["type"], p["title"], p["account_id"], p["location"],
                 json.dumps(p), t, t))
            new += 1
        elif row["status"] in ("pending", "stale"):
            db.execute("UPDATE proposals SET payload=?, status='pending', last_seen=? WHERE key=?",
                       (json.dumps(p), t, p["key"]))
        else:
            skipped += 1
    # pending items the pipeline no longer produces are out of date
    for row in db.execute("SELECT key FROM proposals WHERE status='pending'").fetchall():
        if row["key"] not in keys:
            db.execute("UPDATE proposals SET status='stale' WHERE key=?", (row["key"],))
    db.execute("INSERT INTO runs (ran_at,locations,accounts,produced,new_pending,skipped_decided) "
               "VALUES (?,?,?,?,?,?)", (t, n_locations, n_accounts, len(proposals), new, skipped))
    db.commit()
    return {"produced": len(proposals), "new_pending": new, "skipped_decided": skipped}


def pending(db):
    rows = db.execute("SELECT * FROM proposals WHERE status='pending' ORDER BY type, title").fetchall()
    return [dict(r) | {"payload": json.loads(r["payload"])} for r in rows]


def decide(db, key, status, reviewer_note="", result=None):
    db.execute("UPDATE proposals SET status=?, decided_at=?, reviewer_note=?, result=? WHERE key=?",
               (status, now(), reviewer_note, json.dumps(result) if result else None, key))
    db.commit()
