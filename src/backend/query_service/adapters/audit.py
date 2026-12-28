"""Adapter to the Audit Trail BC.

Connects the Query Service's IAuditTrail port to the audit store. The trail is on unless
``AUDIT_TRAIL_ENABLED=false`` and is appended to ``AUDIT_TRAIL_PATH`` as one JSON object per line (ADR 0001).
"""

from __future__ import annotations

import os
from hashlib import sha256
from pathlib import Path

from backend.audit_trail.domain.entities import QueryEventEntry
from backend.audit_trail.domain.value_objects import hash_identifier
from backend.audit_trail.infrastructure.audit_store import FileAuditStore
from backend.audit_trail.ports.audit_store import IAuditStore
from backend.query_service.domain.request_context import signed_in_user
from backend.query_service.ports.audit import IAuditTrail
from backend.rag_pipeline.utils.logging import StructuredLogger
from backend.shared.utils.directory_utils import get_data_dir

logger = StructuredLogger(__name__)


def _digest(text: str) -> str:
    return sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _switched_off() -> bool:
    return os.getenv("AUDIT_TRAIL_ENABLED", "true").strip().lower() in ("0", "false", "no")


def _configured_store() -> IAuditStore:
    return FileAuditStore(Path(os.getenv("AUDIT_TRAIL_PATH") or get_data_dir() / "audit" / "audit.jsonl"))


class AuditTrailAdapter(IAuditTrail):
    """Record query events in an audit store, storing digests instead of texts and names.

    A failure to record is logged and does not stop the question from being answered.
    """

    def __init__(self, store: IAuditStore | None = None) -> None:
        """Use ``store``, or the file store that the environment configures at the moment of each event."""
        self._store = store

    def log_query_received(self, query_id: str, question: str) -> None:
        self._record(QueryEventEntry(event="question", query_id=query_id, question_hash=_digest(question)))

    def log_retrieval(self, query_id: str, chunk_count: int, strategy: str, document_names: list[str]) -> None:
        documents = sorted({_digest(name) for name in document_names})
        entry = QueryEventEntry(event="retrieval", query_id=query_id, chunk_count=chunk_count, strategy=strategy)
        entry.document_hashes = documents
        self._record(entry)

    def log_answer(self, query_id: str, answer: str) -> None:
        self._record(QueryEventEntry(event="answer", query_id=query_id, answer_hash=_digest(answer)))

    def log_error(self, query_id: str, error_type: str, stage: str) -> None:
        self._record(QueryEventEntry(event="error", query_id=query_id, error_type=error_type, stage=stage))

    def log_access_denied(self, resource_id: str) -> None:
        self._record(QueryEventEntry(event="denied", query_id=resource_id, stage="conversation"))

    def _record(self, entry: QueryEventEntry) -> None:
        if self._store is None and _switched_off():
            return
        user = signed_in_user.get()
        if user:
            entry.user_hash = hash_identifier(str(user.get("username", "")))
            entry.user_role = str(user.get("roles", ""))
        try:
            (self._store or _configured_store()).store(entry)
        except OSError as e:
            logger.error("Audit event could not be recorded", event_type=entry.event, query_id=entry.query_id, error=str(e))
