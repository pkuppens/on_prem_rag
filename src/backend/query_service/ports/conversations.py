"""Port for storing the conversations of signed-in users (openspec/specs/conversation-history)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class StoredConversation:
    """A conversation as stored; ``messages`` are ``{"role": ..., "content": ...}`` in order."""

    conversation_id: str
    owner: str
    created_at: datetime
    updated_at: datetime
    messages: list[dict[str, str]] = field(default_factory=list)


class IConversationStore(ABC):
    """Conversations by identifier. Ownership is checked by the caller.

    Every method first removes the conversations that are older than the retention period.
    """

    @abstractmethod
    def create(self, owner: str) -> StoredConversation:
        """Start an empty conversation."""

    @abstractmethod
    def get(self, conversation_id: str) -> StoredConversation | None:
        """The conversation with its messages, or None."""

    @abstractmethod
    def list_for(self, owner: str) -> list[StoredConversation]:
        """The conversations of ``owner`` without messages, most recently changed first."""

    @abstractmethod
    def append(self, conversation_id: str, question: str, answer: str) -> None:
        """Add one exchange. Does nothing when the conversation no longer exists."""

    @abstractmethod
    def delete(self, conversation_id: str) -> None:
        """Remove the conversation and its messages."""
