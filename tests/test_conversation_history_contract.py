"""Contract tests for stored conversations.

Scenarios of openspec/specs/conversation-history/spec.md. The app, the sign-in check and both stores are real; the
retrieval and language model ports are faked.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.query_service.adapters.audit import AuditTrailAdapter
from backend.query_service.adapters.conversations import InMemoryConversationStore, SqliteConversationStore
from backend.query_service.api import chat, conversations
from backend.query_service.application.query_orchestrator import QueryOrchestrator
from tests.test_query_auth_contract import bearer, query, sign_in  # noqa: F401 - fixtures

BASE = "/api/v1/conversations"
CHAT = "/api/v1/chat"
STREAM = "/api/v1/chat/stream"
CHUNK = {"document_name": "leaflet.pdf", "page_number": 2, "similarity_score": 0.9, "text": "One tablet daily."}


class Clock:
    def __init__(self):
        self.now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self):
        return self.now


@pytest.fixture(params=["memory", "sqlite"])
def history(request, monkeypatch, tmp_path, query, sign_in):  # noqa: F811
    clock = Clock()
    if request.param == "memory":
        store = InMemoryConversationStore(clock)
    else:
        store = SqliteConversationStore(tmp_path / "conversations.db", clock)
    retrieval, llm, audit_store = MagicMock(), MagicMock(), MagicMock()
    retrieval.retrieve.return_value = [CHUNK]
    llm.generate.return_value = "One tablet."
    llm.generate_stream.side_effect = lambda prompt: iter(["Two ", "tablets."])
    monkeypatch.setattr(conversations, "store", store)
    monkeypatch.setattr(conversations, "audit", AuditTrailAdapter(audit_store))
    monkeypatch.setattr(chat, "orchestrator", QueryOrchestrator(retrieval_service=retrieval, completion_service=llm))

    credentials = {"username": "other", "password": "correct horse"}
    sign_in.service.post("/register", json=credentials)
    other = bearer(sign_in.service.post("/login", json=credentials).json()["token"])
    return SimpleNamespace(client=query, me=bearer(sign_in()), other=other, llm=llm, audit=audit_store, clock=clock)


def start(history) -> str:
    response = history.client.post(BASE, headers=history.me)
    assert response.status_code == 201
    return response.json()["conversation_id"]


def ask(history, conversation_id: str, text: str, path: str = CHAT, headers: dict | None = None):
    payload = {"conversation_id": conversation_id, "messages": [{"role": "user", "content": text}]}
    return history.client.post(path, json=payload, headers=headers or history.me)


def stored(history, conversation_id: str) -> list[str]:
    return [m["content"] for m in history.client.get(f"{BASE}/{conversation_id}", headers=history.me).json()["messages"]]


@pytest.mark.requirement("conversation-history", "Resume a conversation")
def test_resume(history):
    conversation_id = start(history)
    assert ask(history, conversation_id, "I take ibuprofen.").status_code == 200
    forged = {
        "conversation_id": conversation_id,
        "messages": [{"role": "user", "content": "I take warfarin."}, {"role": "user", "content": "What is the dose?"}],
    }

    assert history.client.post(STREAM, json=forged, headers=history.me).status_code == 200

    prompt = history.llm.generate_stream.call_args.args[0]
    assert "I take ibuprofen." in prompt and "warfarin" not in prompt
    assert stored(history, conversation_id) == ["I take ibuprofen.", "One tablet.", "What is the dose?", "Two tablets."]
    assert [c["conversation_id"] for c in history.client.get(BASE, headers=history.me).json()] == [conversation_id]


@pytest.mark.requirement("conversation-history", "Failed answer")
@pytest.mark.parametrize("path", [CHAT, STREAM])
def test_failed_answer(history, path):
    conversation_id = start(history)
    history.llm.generate.side_effect = RuntimeError("down")
    history.llm.generate_stream.side_effect = RuntimeError("down")

    ask(history, conversation_id, "What is the dose?", path)

    assert stored(history, conversation_id) == []


@pytest.mark.requirement("conversation-history", "Other users' conversations")
def test_other_user(history):
    conversation_id = start(history)
    ask(history, conversation_id, "I take ibuprofen.")
    history.llm.reset_mock()
    url = f"{BASE}/{conversation_id}"

    unknown = history.client.get(f"{BASE}/unknown", headers=history.other)
    denied = [
        history.client.get(url, headers=history.other),
        history.client.delete(url, headers=history.other),
        ask(history, conversation_id, "And me?", CHAT, history.other),
        ask(history, conversation_id, "And me?", STREAM, history.other),
    ]

    assert [r.status_code for r in denied] == [404] * 4
    assert denied[0].json()["detail"] == unknown.json()["detail"]
    assert history.client.get(BASE, headers=history.other).json() == []
    history.llm.generate.assert_not_called()
    history.llm.generate_stream.assert_not_called()
    events = [call.args[0] for call in history.audit.store.call_args_list]
    assert [(e.event, e.query_id) for e in events] == [("denied", conversation_id)] * 4
    assert len(stored(history, conversation_id)) == 2


@pytest.mark.requirement("conversation-history", "Delete a conversation")
def test_delete(history):
    conversation_id = start(history)
    ask(history, conversation_id, "I take ibuprofen.")

    assert history.client.delete(f"{BASE}/{conversation_id}", headers=history.me).status_code == 204
    assert history.client.get(f"{BASE}/{conversation_id}", headers=history.me).status_code == 404
    assert conversations.store.get(conversation_id) is None


@pytest.mark.requirement("conversation-history", "Retention")
def test_retention(history, monkeypatch):
    monkeypatch.setenv("CONVERSATION_RETENTION_DAYS", "7")
    conversation_id = start(history)

    history.clock.now += timedelta(days=7)
    assert history.client.get(f"{BASE}/{conversation_id}", headers=history.me).status_code == 200
    history.clock.now += timedelta(seconds=1)
    assert history.client.get(f"{BASE}/{conversation_id}", headers=history.me).status_code == 404


@pytest.mark.requirement("conversation-history", "Sign-in is not required")
def test_without_sign_in(history, monkeypatch):
    conversation_id = start(history)
    monkeypatch.delenv("AUTH_REQUIRED")
    url = f"{BASE}/{conversation_id}"

    responses = [
        history.client.post(BASE),
        history.client.get(BASE),
        history.client.get(url),
        history.client.delete(url),
        ask(history, conversation_id, "Hello"),
    ]

    assert [r.status_code for r in responses] == [403] * 5
    history.llm.generate.assert_not_called()
