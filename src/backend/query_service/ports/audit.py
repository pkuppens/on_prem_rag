"""IAuditTrail port — interface for Audit Trail BC.

The Query Service uses this port to record the steps of answering a question for compliance and traceability.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class IAuditTrail(ABC):
    """Port for audit trail logging.

    Implementations receive texts to correlate events and must not store them.
    """

    @abstractmethod
    def log_query_received(self, query_id: str, question: str) -> None:
        """Record that a question was asked."""

    @abstractmethod
    def log_retrieval(self, query_id: str, chunk_count: int, strategy: str, document_names: list[str]) -> None:
        """Record which documents were retrieved as context."""

    @abstractmethod
    def log_answer(self, query_id: str, answer: str) -> None:
        """Record that an answer was generated."""

    @abstractmethod
    def log_error(self, query_id: str, error_type: str, stage: str) -> None:
        """Record that answering failed at ``stage`` ("retrieval" or "generation")."""

    @abstractmethod
    def log_access_denied(self, resource_id: str) -> None:
        """Record that someone asked for a conversation of another user."""
