"""Routes for the stored conversations of the signed-in user."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.query_service.adapters.audit import AuditTrailAdapter
from backend.query_service.adapters.conversations import SqliteConversationStore
from backend.query_service.domain.request_context import signed_in_user
from backend.query_service.ports.audit import IAuditTrail
from backend.query_service.ports.conversations import IConversationStore, StoredConversation

from .middleware.authentication import authentication_required
from .permissions import MAY_ASK

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])

store: IConversationStore = SqliteConversationStore()
audit: IAuditTrail = AuditTrailAdapter()


class ConversationSummary(BaseModel):
    """A conversation without its messages."""

    conversation_id: str
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationSummary):
    """A conversation with its messages."""

    messages: list[dict[str, str]]


def _owner() -> str:
    """User name of the signed-in user; 403 without sign-in, because a conversation needs an owner."""
    user = (signed_in_user.get() or {}) if authentication_required() else {}
    if not user.get("username"):
        raise HTTPException(status_code=403, detail="Conversations are stored only for signed-in users (AUTH_REQUIRED=true)")
    return str(user["username"])


def owned_conversation(conversation_id: str) -> StoredConversation:
    """The conversation, or 404 when it is unknown or belongs to someone else (which is audited)."""
    owner = _owner()
    conversation = store.get(conversation_id)
    if conversation and conversation.owner == owner:
        return conversation
    if conversation:
        audit.log_access_denied(conversation_id)
    raise HTTPException(status_code=404, detail="Conversation not found")


def _summary(conversation: StoredConversation) -> dict:
    return {
        "conversation_id": conversation.conversation_id,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
    }


@router.post("", status_code=201, response_model=ConversationSummary, dependencies=MAY_ASK)
def create_conversation() -> dict:
    """Start an empty conversation."""
    return _summary(store.create(_owner()))


@router.get("", response_model=list[ConversationSummary])
def list_conversations() -> list[dict]:
    """The user's conversations, most recently changed first."""
    return [_summary(c) for c in store.list_for(_owner())]


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: str) -> dict:
    """One conversation with its messages."""
    conversation = owned_conversation(conversation_id)
    return _summary(conversation) | {"messages": conversation.messages}


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str) -> None:
    """Delete a conversation and its messages."""
    store.delete(owned_conversation(conversation_id).conversation_id)
