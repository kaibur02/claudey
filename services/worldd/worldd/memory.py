"""Episodes, learned preferences with evidence, and reflections that cite their sources.

Preferences are never stored on their own: they are the sum of surviving evidence, so forgetting a
memory removes everything derived from it.
"""
from __future__ import annotations

import json
import re
from datetime import timedelta

from .clock import iso
from .db import Store, dumps, new_id
from .errors import WorldError


class Memory:
    def __init__(self, store: Store) -> None:
        self.store = store

    def add(self, kind: str, text: str, *, tags=(), provenance: str = "world", confidence: float = 1.0,
            private: bool = False, preferences: dict[str, float] | None = None, sources=()) -> str:
        memory_id = new_id("m")
        with self.store.write() as tx:
            tx.execute("INSERT INTO memories VALUES(?,?,?,?,?,?,?,?)",
                       (memory_id, kind, text[:1000], dumps(list(tags)), provenance, confidence, int(private),
                        self.store.clock.iso()))
            if self.store.fts:
                tx.execute("INSERT INTO memories_fts(memory_id, text) VALUES(?,?)", (memory_id, text[:1000]))
            for key, delta in (preferences or {}).items():
                tx.execute("INSERT INTO preference_evidence VALUES(?,?,?)", (memory_id, key, delta))
            for source in sources:
                tx.execute("INSERT OR IGNORE INTO memory_sources VALUES(?,?)", (memory_id, source))
        return memory_id

    def preferences(self) -> dict[str, float]:
        rows = self.store.all("SELECT key, SUM(delta) AS total FROM preference_evidence GROUP BY key")
        return {row["key"]: max(-1.0, min(1.0, row["total"])) for row in rows}

    def evidence(self, key: str) -> list[str]:
        return [r["memory_id"] for r in self.store.all("SELECT memory_id FROM preference_evidence WHERE key=?", (key,))]

    def recent(self, limit: int = 50, kind: str | None = None) -> list[dict]:
        sql = "SELECT * FROM memories" + (" WHERE kind=?" if kind else "") + " ORDER BY at DESC, rowid DESC LIMIT ?"
        rows = self.store.all(sql, (kind, limit) if kind else (limit,))
        return [self._public(row) for row in rows]

    def search(self, query: str, limit: int = 10) -> list[dict]:
        words = re.findall(r"\w+", query)[:8]
        if not words:
            return []
        if self.store.fts:
            match = " OR ".join(f'"{word}"' for word in words)
            rows = self.store.all(
                "SELECT m.* FROM memories_fts f JOIN memories m ON m.id=f.memory_id "
                "WHERE memories_fts MATCH ? ORDER BY bm25(memories_fts), m.at DESC LIMIT ?", (match, limit))
        else:
            rows = self.store.all("SELECT * FROM memories WHERE text LIKE ? ORDER BY at DESC LIMIT ?",
                                  (f"%{words[0]}%", limit))
        return [self._public(row) for row in rows]

    def forget(self, memory_id: str) -> list[str]:
        """Delete a memory, every summary derived from it, and their index entries."""
        with self.store.write() as tx:
            if not tx.one("SELECT 1 FROM memories WHERE id=?", (memory_id,)):
                raise WorldError("not_found", "No such memory", 404)
            doomed, frontier = [memory_id], [memory_id]
            while frontier:
                current = frontier.pop()
                for row in tx.all("SELECT memory_id FROM memory_sources WHERE source_id=?", (current,)):
                    if row["memory_id"] not in doomed:
                        doomed.append(row["memory_id"])
                        frontier.append(row["memory_id"])
            for item in doomed:
                if self.store.fts:
                    tx.execute("DELETE FROM memories_fts WHERE memory_id=?", (item,))
                tx.execute("DELETE FROM memories WHERE id=?", (item,))
            tx.audit("memory.forgotten", {"count": len(doomed)})
            tx.emit("memory.forgotten", {"ids": doomed})
        return doomed

    def prune(self, retention_days: int) -> int:
        cutoff = iso(self.store.clock.utc() - timedelta(days=retention_days))
        old = [r["id"] for r in self.store.all("SELECT id FROM memories WHERE at < ?", (cutoff,))]
        removed = 0
        for memory_id in old:
            if self.store.one("SELECT 1 FROM memories WHERE id=?", (memory_id,)):
                removed += len(self.forget(memory_id))
        return removed

    @staticmethod
    def _public(row) -> dict:
        return {"id": row["id"], "kind": row["kind"], "text": row["text"], "tags": json.loads(row["tags"]),
                "provenance": row["provenance"], "confidence": row["confidence"],
                "private": bool(row["private"]), "at": row["at"]}
