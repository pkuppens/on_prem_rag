"""Conversation stores: in memory (tests) and SQLite (default)."""

from __future__ import annotations

import os
import sqlite3
import uuid
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.query_service.ports.conversations import IConversationStore, StoredConversation
from backend.shared.utils.directory_utils import get_data_dir

DEFAULT_RETENTION_DAYS = 30
Clock = Callable[[], datetime]


def _now() -> datetime:
    return datetime.now(UTC)


def retention_period() -> timedelta:
    """``CONVERSATION_RETENTION_DAYS``, 30 days when unset.

    Raises:
        ValueError: If the setting is not a positive whole number.
    """
    days = int(os.getenv("CONVERSATION_RETENTION_DAYS") or DEFAULT_RETENTION_DAYS)
    if days < 1:
        raise ValueError("CONVERSATION_RETENTION_DAYS must be at least 1")
    return timedelta(days=days)


def _exchange(question: str, answer: str) -> list[dict[str, str]]:
    return [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]


class InMemoryConversationStore(IConversationStore):
    """Conversations that last as long as the process."""

    def __init__(self, clock: Clock = _now) -> None:
        self._clock = clock
        self._conversations: dict[str, StoredConversation] = {}

    def _purge(self) -> None:
        oldest = self._clock() - retention_period()
        for key in [k for k, c in self._conversations.items() if c.updated_at < oldest]:
            del self._conversations[key]

    def create(self, owner: str) -> StoredConversation:
        self._purge()
        now = self._clock()
        conversation = StoredConversation(uuid.uuid4().hex, owner, now, now)
        self._conversations[conversation.conversation_id] = conversation
        return conversation

    def get(self, conversation_id: str) -> StoredConversation | None:
        self._purge()
        return self._conversations.get(conversation_id)

    def list_for(self, owner: str) -> list[StoredConversation]:
        self._purge()
        own = [replace(c, messages=[]) for c in self._conversations.values() if c.owner == owner]
        return sorted(own, key=lambda c: c.updated_at, reverse=True)

    def append(self, conversation_id: str, question: str, answer: str) -> None:
        self._purge()
        current = self._conversations.get(conversation_id)
        if current:
            messages = current.messages + _exchange(question, answer)
            self._conversations[conversation_id] = replace(current, updated_at=self._clock(), messages=messages)

    def delete(self, conversation_id: str) -> None:
        self._purge()
        self._conversations.pop(conversation_id, None)


class SqliteConversationStore(IConversationStore):
    """Conversations in one SQLite file; deleted rows are overwritten."""

    def __init__(self, path: Path | None = None, clock: Clock = _now) -> None:
        """Use ``path``, or the file that ``CONVERSATIONS_DB_PATH`` names at the moment of each call."""
        self._path = path
        self._clock = clock

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        path = self._path or Path(os.getenv("CONVERSATIONS_DB_PATH") or get_data_dir() / "conversations" / "conversations.db")
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute(
                "CREATE TABLE IF NOT EXISTS conversations "
                "(id TEXT PRIMARY KEY, owner TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, "
                "conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE, "
                "role TEXT NOT NULL, content TEXT NOT NULL)"
            )
            # Timestamps are UTC in one ISO format, so they compare as text.
            oldest = (self._clock() - retention_period()).isoformat(timespec="microseconds")
            connection.execute("DELETE FROM conversations WHERE updated_at < ?", (oldest,))
            yield connection

    def _timestamp(self) -> str:
        return self._clock().isoformat(timespec="microseconds")

    @staticmethod
    def _conversation(row: tuple[str, str, str, str], messages: list[dict[str, str]]) -> StoredConversation:
        return StoredConversation(row[0], row[1], datetime.fromisoformat(row[2]), datetime.fromisoformat(row[3]), messages)

    def create(self, owner: str) -> StoredConversation:
        with self._transaction() as db:
            now = self._timestamp()
            row = (uuid.uuid4().hex, owner, now, now)
            db.execute("INSERT INTO conversations VALUES (?, ?, ?, ?)", row)
        return self._conversation(row, [])

    def get(self, conversation_id: str) -> StoredConversation | None:
        with self._transaction() as db:
            row = db.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
            if row is None:
                return None
            found = db.execute("SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id", (conversation_id,))
            return self._conversation(row, [{"role": role, "content": content} for role, content in found])

    def list_for(self, owner: str) -> list[StoredConversation]:
        with self._transaction() as db:
            rows = db.execute("SELECT * FROM conversations WHERE owner = ? ORDER BY updated_at DESC", (owner,)).fetchall()
        return [self._conversation(row, []) for row in rows]

    def append(self, conversation_id: str, question: str, answer: str) -> None:
        with self._transaction() as db:
            changed = db.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (self._timestamp(), conversation_id))
            if changed.rowcount:
                db.executemany(
                    "INSERT INTO messages (conversation_id, role, content) VALUES (?, ?, ?)",
                    [(conversation_id, m["role"], m["content"]) for m in _exchange(question, answer)],
                )

    def delete(self, conversation_id: str) -> None:
        with self._transaction() as db:
            db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
