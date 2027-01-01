"""Saved conversations, ratings and the usage figures derived from them (SQLite, standard library only).

There are no user accounts, so every row belongs to an anonymous owner: a random id the browser keeps and
sends as ``X-Client-Id``. Only its hash is stored, and every query is scoped to it, so people sharing one
server don't see each other's questions.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import statistics
import threading
import time
import uuid
from collections import Counter
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
CREATE INDEX IF NOT EXISTS conversations_owner ON conversations (owner, updated DESC);
CREATE TABLE IF NOT EXISTS turns (
  id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
  question TEXT NOT NULL, answer TEXT NOT NULL, payload TEXT NOT NULL, writer TEXT NOT NULL, found INTEGER NOT NULL,
  took_ms INTEGER NOT NULL, rating INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tests (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, question TEXT NOT NULL, relevant TEXT NOT NULL, type TEXT NOT NULL,
  created REAL NOT NULL, UNIQUE (owner, question));
CREATE INDEX IF NOT EXISTS turns_conversation ON turns (conversation_id, created);
"""
PAYLOAD = ("citations", "research", "sub_queries", "cached", "sources")


def owner_of(client_id: str) -> str:
    return hashlib.sha256(client_id.encode()).hexdigest()[:32]


def new_id() -> str:
    return uuid.uuid4().hex


def title_of(question: str, limit: int = 70) -> str:
    text = " ".join(question.split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


class HistoryStore:
    def __init__(self, path: str, max_conversations: int = 500):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.max_conversations = max_conversations
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)
        if "pinned" not in {r["name"] for r in self._db.execute("PRAGMA table_info(conversations)")}:      # made by 0.5.0
            self._db.execute("ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _all(self, sql: str, *args) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args)]

    def _write(self, sql: str, *args) -> int:
        with self._lock, self._db:
            return self._db.execute(sql, args).rowcount

    # -- conversations ---------------------------------------------------------------------------
    def list(self, owner: str) -> list[dict]:
        return self._all("SELECT c.id, c.title, c.created, c.updated, c.pinned, COUNT(t.id) AS turns FROM conversations c "
                         "LEFT JOIN turns t ON t.conversation_id = c.id WHERE c.owner = ? "
                         "GROUP BY c.id ORDER BY c.pinned DESC, c.updated DESC", owner)

    def get(self, owner: str, cid: str) -> dict | None:
        rows = self._all("SELECT id, title, created, updated, pinned FROM conversations WHERE id = ? AND owner = ?", cid, owner)
        return {**rows[0], "turns": self._turns("t.conversation_id = ?", owner, cid)} if rows else None

    def _turns(self, where: str, owner: str, *args) -> list[dict]:
        rows = self._all(f"SELECT t.* FROM turns t JOIN conversations c ON c.id = t.conversation_id "
                         f"WHERE c.owner = ? AND {where} ORDER BY t.created, t.rowid", owner, *args)
        return [{**{k: v for k, v in r.items() if k != "payload"}, "found": bool(r["found"]),
                 **json.loads(r["payload"])} for r in rows]

    def add_turn(self, owner: str, cid: str, question: str, answer: dict, writer: str, took_ms: int) -> str | None:
        """Save a finished exchange, creating the conversation on its first one. None if ``cid`` isn't the owner's."""
        tid, now = new_id(), time.time()
        found = any(r["status"] in ("docs", "tools") for r in answer["research"])
        payload = json.dumps({k: answer.get(k) for k in PAYLOAD}, default=str)
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO conversations (id, owner, title, created, updated) VALUES (?, ?, ?, ?, ?)",
                             (cid, owner, title_of(question), now, now))
            if not self._db.execute("UPDATE conversations SET updated = ? WHERE id = ? AND owner = ?",
                                    (now, cid, owner)).rowcount:
                return None
            self._db.execute("INSERT INTO turns VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
                             (tid, cid, question, answer["answer"], payload, writer, found, took_ms, now))
            self._db.execute("DELETE FROM conversations WHERE owner = ? AND id NOT IN (SELECT id FROM conversations "
                             "WHERE owner = ? ORDER BY pinned DESC, updated DESC LIMIT ?)", (owner, owner, self.max_conversations))
        return tid

    def rename(self, owner: str, cid: str, title: str) -> bool:
        return self._write("UPDATE conversations SET title = ? WHERE id = ? AND owner = ?", title, cid, owner) > 0

    def pin(self, owner: str, cid: str, pinned: bool) -> bool:
        return self._write("UPDATE conversations SET pinned = ? WHERE id = ? AND owner = ?", int(pinned), cid, owner) > 0

    def delete(self, owner: str, cid: str | None = None) -> int:
        if cid is None:
            return self._write("DELETE FROM conversations WHERE owner = ?", owner)
        return self._write("DELETE FROM conversations WHERE id = ? AND owner = ?", cid, owner)

    def rate(self, owner: str, tid: str, rating: int) -> bool:
        return self._write("UPDATE turns SET rating = ? WHERE id = ? AND conversation_id IN "
                           "(SELECT id FROM conversations WHERE owner = ?)", rating, tid, owner) > 0

    # -- test questions --------------------------------------------------------------------------
    def tests(self, owner: str) -> list[dict]:
        rows = self._all("SELECT id, question, relevant, type, created FROM tests WHERE owner = ? ORDER BY created DESC, rowid DESC", owner)
        return [{**r, "relevant": json.loads(r["relevant"])} for r in rows]

    def save_test(self, owner: str, question: str, relevant: list[str], kind: str, limit: int) -> dict | None:
        """Add a question, or change the documents of one that is already there. None when the list is full."""
        with self._lock, self._db:
            known = self._db.execute("SELECT 1 FROM tests WHERE owner = ? AND question = ?", (owner, question)).fetchone()
            if not known and self._db.execute("SELECT COUNT(*) FROM tests WHERE owner = ?", (owner,)).fetchone()[0] >= limit:
                return None
            self._db.execute("INSERT INTO tests VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (owner, question) DO UPDATE SET "
                             "relevant = excluded.relevant, type = excluded.type",
                             (new_id(), owner, question, json.dumps(relevant), kind, time.time()))
        return next(t for t in self.tests(owner) if t["question"] == question)

    def delete_test(self, owner: str, test_id: str) -> bool:
        return self._write("DELETE FROM tests WHERE id = ? AND owner = ?", test_id, owner) > 0

    def document_moved(self, old: str, new: str) -> None:
        """Keep everyone's test questions pointing at a document that changed its path."""
        with self._lock, self._db:
            for row in self._db.execute("SELECT id, relevant FROM tests").fetchall():
                paths = json.loads(row["relevant"])
                if old in paths:
                    self._db.execute("UPDATE tests SET relevant = ? WHERE id = ?", (json.dumps([new if p == old else p for p in paths]), row["id"]))

    # -- figures ---------------------------------------------------------------------------------
    def insights(self, owner: str, days: int) -> dict:
        now = time.time()
        turns = self._turns("t.created >= ?", owner, now - days * 86400)
        sources: Counter = Counter()
        for t in turns:
            sources.update({c["source"] for c in t["citations"] if not c.get("low_confidence")})
        gaps = [{"question": t["question"], "conversation_id": t["conversation_id"], "created": t["created"],
                 "reason": "not_found" if not t["found"] else "unhelpful"}
                for t in reversed(turns) if not t["found"] or t["rating"] < 0]
        took = [t["took_ms"] for t in turns if not t["cached"]]
        return {"days": days, "questions": len(turns), "answered": sum(t["found"] for t in turns),
                "helpful": sum(t["rating"] > 0 for t in turns), "unhelpful": sum(t["rating"] < 0 for t in turns),
                "saved": sum(bool(t["cached"]) for t in turns),
                "median_ms": int(statistics.median(took)) if took else None,
                "asked_at": [round(t["created"]) for t in turns],            # grouped by local day in the browser
                "writers": dict(Counter(t["writer"] for t in turns)),
                "sources": [{"source": s, "count": n} for s, n in sources.most_common(8)],
                "cited": sorted(sources), "gaps": gaps[:20]}
