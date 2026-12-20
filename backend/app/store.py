"""Persistence (SQLite for the hackathon; same schema maps 1:1 to PostgreSQL)
and the tamper-evident audit trail (SHA-256 hash chain)."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.getenv("ARCHILENS_DB") or Path(__file__).resolve().parent.parent / "data" / "archilens.db")
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
_lock = threading.RLock()
_conn = sqlite3.connect(DB_PATH, check_same_thread=False)
_conn.row_factory = sqlite3.Row

_conn.executescript(
    """
CREATE TABLE IF NOT EXISTS submissions (
  id TEXT PRIMARY KEY, created_at TEXT, updated_at TEXT, parent_id TEXT, revision INTEGER,
  applicant TEXT, authority TEXT, scheme TEXT, plot_no TEXT, declared_marla REAL,
  file_name TEXT, file_sha256 TEXT, source_type TEXT, status TEXT, verdict TEXT, data TEXT
);
CREATE TABLE IF NOT EXISTS audit (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, actor TEXT, actor_type TEXT, action TEXT,
  submission_id TEXT, payload TEXT, prev_hash TEXT, hash TEXT
);
CREATE TABLE IF NOT EXISTS packs (
  id TEXT, version TEXT, created_at TEXT, data TEXT, PRIMARY KEY (id, version)
);
CREATE TABLE IF NOT EXISTS tickets (
  id TEXT PRIMARY KEY, created_at TEXT, updated_at TEXT, status TEXT, data TEXT
);
CREATE TABLE IF NOT EXISTS drafts (
  id TEXT PRIMARY KEY, created_at TEXT, pack_id TEXT, status TEXT, data TEXT
);
"""
)
_conn.commit()

GENESIS = "0" * 64


def _all(sql: str, args: tuple = ()) -> list:
    with _lock:
        return _conn.execute(sql, args).fetchall()


def _one(sql: str, args: tuple = ()):
    with _lock:
        return _conn.execute(sql, args).fetchone()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


# ---------------------------------------------------------------- audit trail
def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def audit(action: str, actor: str, actor_type: str, submission_id: str | None = None, payload: dict | None = None) -> dict:
    with _lock:
        row = _conn.execute("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
        prev = row["hash"] if row else GENESIS
        rec = {
            "ts": now(),
            "actor": actor,
            "actor_type": actor_type,
            "action": action,
            "submission_id": submission_id,
            "payload": payload or {},
        }
        h = hashlib.sha256((prev + _canon(rec)).encode()).hexdigest()
        _conn.execute(
            "INSERT INTO audit (ts, actor, actor_type, action, submission_id, payload, prev_hash, hash) VALUES (?,?,?,?,?,?,?,?)",
            (rec["ts"], actor, actor_type, action, submission_id, _canon(rec["payload"]), prev, h),
        )
        _conn.commit()
        return {**rec, "prev_hash": prev, "hash": h}


def audit_list(submission_id: str | None = None, limit: int = 500) -> list[dict]:
    q = "SELECT * FROM audit"
    args: tuple = ()
    if submission_id:
        q += " WHERE submission_id = ?"
        args = (submission_id,)
    q += " ORDER BY seq DESC LIMIT ?"
    rows = _all(q, args + (limit,))
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]


def audit_verify() -> dict:
    prev = GENESIS
    n = 0
    for r in _all("SELECT * FROM audit ORDER BY seq ASC"):
        rec = {
            "ts": r["ts"],
            "actor": r["actor"],
            "actor_type": r["actor_type"],
            "action": r["action"],
            "submission_id": r["submission_id"],
            "payload": json.loads(r["payload"]),
        }
        h = hashlib.sha256((prev + _canon(rec)).encode()).hexdigest()
        if r["prev_hash"] != prev or r["hash"] != h:
            return {"valid": False, "checked": n, "broken_at_seq": r["seq"]}
        prev = h
        n += 1
    return {"valid": True, "checked": n, "head": prev}


# ---------------------------------------------------------------- submissions
def save_submission(s: dict) -> None:
    with _lock:
        _conn.execute(
            """INSERT OR REPLACE INTO submissions
            (id, created_at, updated_at, parent_id, revision, applicant, authority, scheme, plot_no, declared_marla,
             file_name, file_sha256, source_type, status, verdict, data) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                s["id"], s["created_at"], now(), s.get("parent_id"), s.get("revision", 1), s.get("applicant"),
                s.get("authority"), s.get("scheme"), s.get("plot_no"), s.get("declared_marla"), s.get("file_name"),
                s.get("file_sha256"), s.get("source_type"), s.get("status"), s.get("verdict"), json.dumps(s["data"]),
            ),
        )
        _conn.commit()


def get_submission(sid: str) -> dict | None:
    r = _one("SELECT * FROM submissions WHERE id = ?", (sid,))
    if not r:
        return None
    d = dict(r)
    d["data"] = json.loads(d["data"])
    return d


def list_submissions() -> list[dict]:
    rows = _all(
        "SELECT id, created_at, updated_at, parent_id, revision, applicant, authority, scheme, plot_no, declared_marla, "
        "file_name, source_type, status, verdict FROM submissions ORDER BY created_at DESC"
    )
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- rule packs
def save_pack(pack: dict) -> None:
    with _lock:
        _conn.execute(
            "INSERT OR REPLACE INTO packs (id, version, created_at, data) VALUES (?,?,?,?)",
            (pack["id"], pack["version"], now(), json.dumps(pack)),
        )
        _conn.commit()


def latest_pack(pack_id: str) -> dict | None:
    r = _one("SELECT data FROM packs WHERE id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1", (pack_id,))
    return json.loads(r["data"]) if r else None


def pack_versions(pack_id: str) -> list[dict]:
    rows = _all("SELECT version, created_at FROM packs WHERE id = ? ORDER BY created_at DESC, rowid DESC", (pack_id,))
    return [dict(r) for r in rows]


def all_latest_packs() -> list[dict]:
    ids = [r["id"] for r in _all("SELECT DISTINCT id FROM packs")]
    return [latest_pack(i) for i in ids]


# ---------------------------------------------------------------- rule drafts
def save_draft(d: dict) -> None:
    with _lock:
        _conn.execute(
            "INSERT OR REPLACE INTO drafts (id, created_at, pack_id, status, data) VALUES (?,?,?,?,?)",
            (d["id"], d["created_at"], d["pack_id"], d["status"], json.dumps(d)),
        )
        _conn.commit()


def list_drafts() -> list[dict]:
    return [json.loads(r["data"]) for r in _all("SELECT data FROM drafts ORDER BY created_at DESC")]


def get_draft(did: str) -> dict | None:
    r = _one("SELECT data FROM drafts WHERE id = ?", (did,))
    return json.loads(r["data"]) if r else None


# ---------------------------------------------------------------- help desk tickets
def save_ticket(t: dict) -> None:
    with _lock:
        _conn.execute(
            "INSERT OR REPLACE INTO tickets (id, created_at, updated_at, status, data) VALUES (?,?,?,?,?)",
            (t["id"], t["created_at"], now(), t["status"], json.dumps(t)),
        )
        _conn.commit()


def get_ticket(tid: str) -> dict | None:
    r = _one("SELECT data FROM tickets WHERE id = ?", (tid,))
    return json.loads(r["data"]) if r else None


def list_tickets() -> list[dict]:
    return [json.loads(r["data"]) for r in _all("SELECT data FROM tickets ORDER BY created_at DESC")]
