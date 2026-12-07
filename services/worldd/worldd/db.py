"""SQLite store with one logical writer. State, action record and outbox event commit together."""
from __future__ import annotations

import errno
import json
import os
import secrets
import signal
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from .clock import Clock

SCHEMA_VERSION = 4

MIGRATIONS: dict[int, str] = {
    1: """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE creatures(id TEXT PRIMARY KEY, name TEXT NOT NULL, profile_rev INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE world_state(id INTEGER PRIMARY KEY CHECK(id=1), world_id TEXT NOT NULL, doc TEXT NOT NULL, saved_at TEXT NOT NULL);
-- events is the transactional outbox: consumers hold a (epoch, seq) replay cursor.
CREATE TABLE events(epoch TEXT NOT NULL, seq INTEGER NOT NULL, at TEXT NOT NULL, tick INTEGER NOT NULL,
  type TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(epoch, seq));
CREATE TABLE idempotency(operation TEXT NOT NULL, key TEXT NOT NULL, payload_hash TEXT NOT NULL,
  status INTEGER NOT NULL, response TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(operation, key));
CREATE TABLE settings_versions(rev INTEGER PRIMARY KEY, doc TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE projects(id TEXT PRIMARY KEY, tool TEXT NOT NULL, subject TEXT NOT NULL, title TEXT NOT NULL,
  status TEXT NOT NULL, plan TEXT NOT NULL, cursor INTEGER NOT NULL, evidence TEXT NOT NULL,
  artifact_id TEXT, attempts INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE actions(key TEXT PRIMARY KEY, type TEXT NOT NULL, project_id TEXT, target_id TEXT,
  revision INTEGER, payload_hash TEXT NOT NULL, result TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE artifacts(id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects(id), kind TEXT NOT NULL,
  title TEXT NOT NULL, filename TEXT NOT NULL, visibility TEXT NOT NULL, revision INTEGER NOT NULL,
  provenance TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE artifact_versions(artifact_id TEXT NOT NULL REFERENCES artifacts(id), revision INTEGER NOT NULL,
  digest TEXT NOT NULL, size INTEGER NOT NULL, mime TEXT NOT NULL,
  render_digest TEXT, render_size INTEGER, at TEXT NOT NULL, PRIMARY KEY(artifact_id, revision));
CREATE TABLE memories(id TEXT PRIMARY KEY, kind TEXT NOT NULL, text TEXT NOT NULL, tags TEXT NOT NULL,
  provenance TEXT NOT NULL, confidence REAL NOT NULL, private INTEGER NOT NULL, at TEXT NOT NULL);
CREATE TABLE memory_sources(memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
  source_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE, PRIMARY KEY(memory_id, source_id));
CREATE TABLE preference_evidence(memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
  key TEXT NOT NULL, delta REAL NOT NULL, PRIMARY KEY(memory_id, key));
CREATE TABLE messages(id TEXT PRIMARY KEY, role TEXT NOT NULL, body TEXT NOT NULL, artifact_ids TEXT NOT NULL,
  reply_to TEXT, client_id TEXT UNIQUE, status TEXT NOT NULL, at TEXT NOT NULL, read_at TEXT);
CREATE TABLE jobs(id TEXT PRIMARY KEY, role TEXT NOT NULL, route TEXT NOT NULL, project_id TEXT,
  status TEXT NOT NULL, generation INTEGER NOT NULL, fence INTEGER NOT NULL, target_id TEXT,
  expected_revision INTEGER, settings_rev INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE reservations(attempt_id TEXT PRIMARY KEY, job_id TEXT NOT NULL, route TEXT NOT NULL,
  at TEXT NOT NULL, reserved_ms INTEGER NOT NULL, used_ms INTEGER, state TEXT NOT NULL);
CREATE TABLE settlements(attempt_id TEXT NOT NULL, kind TEXT NOT NULL, usage TEXT NOT NULL, at TEXT NOT NULL,
  PRIMARY KEY(attempt_id, kind));
CREATE TABLE runs(id TEXT PRIMARY KEY, role TEXT NOT NULL, route TEXT NOT NULL, reason TEXT NOT NULL,
  status TEXT NOT NULL, duration_ms INTEGER NOT NULL, usage TEXT NOT NULL, settings_rev INTEGER NOT NULL,
  job_id TEXT, at TEXT NOT NULL);
CREATE TABLE sessions(token_hash TEXT PRIMARY KEY, csrf TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE TABLE operations(id TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL, detail TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE audit(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, detail TEXT NOT NULL, at TEXT NOT NULL);
CREATE INDEX events_at ON events(at);
CREATE INDEX runs_at ON runs(at);
CREATE INDEX reservations_at ON reservations(at);
""",
    2: """
CREATE TABLE spend(attempt_id TEXT PRIMARY KEY, at TEXT NOT NULL, reserved_micros INTEGER NOT NULL,
  actual_micros INTEGER);
""",
    3: """
CREATE TABLE requests(id TEXT PRIMARY KEY, message_id TEXT, tool TEXT NOT NULL, subject TEXT NOT NULL,
  brief TEXT NOT NULL, title TEXT, status TEXT NOT NULL, project_id TEXT, created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL);
""",
    4: """
CREATE TABLE arrangements(id TEXT PRIMARY KEY, title TEXT NOT NULL, doc TEXT NOT NULL, changes TEXT NOT NULL,
  status TEXT NOT NULL, broken INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, applied_at TEXT);
""",
}


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def dumps(value) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


class Tx:
    def __init__(self, store: "Store") -> None:
        self.store = store
        self.events: list[dict] = []

    def execute(self, sql: str, params=()):
        return self.store.conn.execute(sql, params)

    def one(self, sql: str, params=()):
        return self.store.conn.execute(sql, params).fetchone()

    def all(self, sql: str, params=()):
        return self.store.conn.execute(sql, params).fetchall()

    def emit(self, type_: str, data: dict) -> dict:
        epoch = self.store.meta("epoch")
        seq = self.one("SELECT COALESCE(MAX(seq),0)+1 AS s FROM events WHERE epoch=?", (epoch,))["s"]
        event = {"schemaVersion": 1, "epoch": epoch, "seq": seq, "tick": self.store.tick,
                 "type": type_, "at": self.store.clock.iso(), "data": data}
        self.execute("INSERT INTO events(epoch,seq,at,tick,type,data) VALUES(?,?,?,?,?,?)",
                     (epoch, seq, event["at"], event["tick"], type_, dumps(data)))
        self.events.append(event)
        return event

    def audit(self, kind: str, detail: dict) -> None:
        self.execute("INSERT INTO audit(kind,detail,at) VALUES(?,?,?)", (kind, dumps(detail), self.store.clock.iso()))


class Store:
    def __init__(self, path: Path, clock: Clock) -> None:
        self.path = Path(path)
        self.clock = clock
        self.tick = 0
        self.listeners: list = []
        self.degraded: str | None = None
        self._lock = threading.RLock()
        self._tx: Tx | None = None
        self.conn = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
        os.chmod(self.path, 0o600)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self.fts = self._probe_fts()
        self._migrate()

    def _probe_fts(self) -> bool:
        try:
            self.conn.execute("CREATE VIRTUAL TABLE temp.fts_probe USING fts5(x)")
            self.conn.execute("DROP TABLE temp.fts_probe")
            return True
        except sqlite3.OperationalError:
            return False

    def _migrate(self) -> None:
        current = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if current > SCHEMA_VERSION:
            raise RuntimeError(f"database schema {current} is newer than this release ({SCHEMA_VERSION})")
        if current and current < SCHEMA_VERSION:
            backup = sqlite3.connect(self.path.with_suffix(f".pre-v{SCHEMA_VERSION}.bak"))
            self.conn.backup(backup)
            backup.close()
        for version in range(current + 1, SCHEMA_VERSION + 1):
            self.conn.executescript(f"BEGIN;{MIGRATIONS[version]}PRAGMA user_version={version};COMMIT;")
        if self.fts:
            self.conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(memory_id UNINDEXED, text)")

    @contextmanager
    def write(self):
        with self._lock:
            if self._tx is not None:  # joined into the outer transaction
                yield self._tx
                return
            tx = Tx(self)
            try:
                self.conn.execute("BEGIN IMMEDIATE")
                self._tx = tx
                yield tx
                self.conn.execute("COMMIT")
            except BaseException as exc:
                if self.conn.in_transaction:
                    self.conn.execute("ROLLBACK")
                if _disk_full(exc):
                    self.degraded = "disk_full"
                raise
            finally:
                self._tx = None
        if tx.events:
            fault("kill_after_commit:" + tx.events[-1]["type"])
            for listener in list(self.listeners):
                listener(tx.events)

    def one(self, sql: str, params=()):
        with self._lock:
            return self.conn.execute(sql, params).fetchone()

    def all(self, sql: str, params=()):
        with self._lock:
            return self.conn.execute(sql, params).fetchall()

    def meta(self, key: str, default: str | None = None) -> str | None:
        row = self.one("SELECT value FROM meta WHERE key=?", (key,))
        return row["value"] if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self.write() as tx:
            tx.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (key, value))

    def close(self) -> None:
        with self._lock:
            self.conn.close()


def _disk_full(exc: BaseException) -> bool:
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return True
    return isinstance(exc, sqlite3.OperationalError) and "disk is full" in str(exc)


def fault(point: str) -> None:
    """Crash-test hook: SIGKILL the process at a named point when the environment asks for it."""
    if os.environ.get("CLAUDEY_FAULT") == point:
        os.kill(os.getpid(), signal.SIGKILL)
