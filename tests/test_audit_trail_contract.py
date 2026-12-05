"""Contract tests: questions asked over the API leave an audit trail without their text.

Scenarios of openspec/specs/audit-trail/spec.md (SR-011, ADR 0001). Real routes, orchestrator and file store; only
retrieval and the language model are replaced.
"""

import json
from itertools import count
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.audit_trail.infrastructure.audit_store import FileAuditStore
from backend.audit_trail.ports.audit_store import AuditQuery
from backend.query_service.api import ask, chat
from backend.query_service.api.app import app
from backend.query_service.domain.request_context import signed_in_user

QUESTION = "Does Jan Jansen take ibuprofen?"
ANSWER = "Jansen takes it twice a day."
CHUNK = {"text": "Jansen: ibuprofen.", "document_name": "jansen.pdf", "page_number": 1, "similarity_score": 0.9}
_clients = count()


@pytest.fixture
def trail(tmp_path, monkeypatch):
    path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("AUDIT_TRAIL_PATH", str(path))
    monkeypatch.delenv("AUDIT_TRAIL_ENABLED", raising=False)
    return path


@pytest.fixture
def backends():
    """Retrieval and language model behind both question routes."""
    retrieval, llm = MagicMock(), MagicMock()
    retrieval.retrieve.return_value = [dict(CHUNK)]
    llm.generate.return_value = ANSWER
    llm.generate_stream.side_effect = lambda prompt: (word for word in ["Jansen takes ", "it twice a day."])
    patches = [
        patch.object(route.orchestrator, name, fake)
        for route in (ask, chat)
        for name, fake in (("_retrieval", retrieval), ("_llm", llm))
    ]
    for active in patches:
        active.start()
    yield retrieval, llm
    for active in patches:
        active.stop()


def post(path: str, body: dict):
    return TestClient(app, client=(f"audit-{next(_clients)}", 50000)).post(path, json=body)


def events(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def message(**extra) -> dict:
    return {"messages": [{"role": "user", "content": QUESTION}], **extra}


ROUTES = [("/api/v1/qa", {"question": QUESTION}), ("/api/v1/chat", message()), ("/api/v1/chat/stream", message())]


@pytest.mark.requirement("audit-trail", "Answered question")
@pytest.mark.parametrize(("path", "body"), ROUTES)
def test_question_retrieval_and_answer(trail, backends, path, body):
    assert post(path, body).status_code == 200

    recorded = events(trail)
    assert [e["event"] for e in recorded] == ["question", "retrieval", "answer"]
    assert len({e["query_id"] for e in recorded}) == 1
    assert recorded[1]["chunk_count"] == 1 and len(recorded[1]["document_hashes"]) == 1
    assert recorded[0]["question_hash"] and recorded[2]["answer_hash"]
    assert len(FileAuditStore(trail).query(AuditQuery())) == 3


@pytest.mark.requirement("audit-trail", "No text or names")
@pytest.mark.parametrize(("path", "body"), ROUTES)
def test_no_text_in_the_trail(trail, backends, path, body):
    post(path, body)

    assert "jans" not in trail.read_text(encoding="utf-8").lower()


@pytest.mark.requirement("audit-trail", "Answer without retrieval")
def test_direct_chat(trail, backends):
    post("/api/v1/chat/stream", message(direct=True))

    assert [e["event"] for e in events(trail)] == ["question", "answer"]


@pytest.mark.requirement("audit-trail", "Failed step")
@pytest.mark.parametrize("stage", ["retrieval", "generation"])
@pytest.mark.parametrize(("path", "body"), [*ROUTES, ("/api/v1/chat/stream", message(direct=True))])
def test_failure(trail, backends, stage, path, body):
    if stage == "retrieval" and body.get("direct"):
        pytest.skip("a direct answer retrieves nothing")
    retrieval, llm = backends
    error = RuntimeError(f"cannot handle {QUESTION}")
    if stage == "retrieval":
        retrieval.retrieve.side_effect = error
    else:
        llm.generate.side_effect = llm.generate_stream.side_effect = error

    post(path, body)

    last = events(trail)[-1]
    assert (last["event"], last["stage"], last["error_type"]) == ("error", stage, "RuntimeError")
    assert "jans" not in trail.read_text(encoding="utf-8").lower()


def test_failed_direct_answer(trail, backends):
    backends[1].generate.side_effect = RuntimeError("down")

    with pytest.raises(RuntimeError):
        chat.orchestrator.generate_direct(QUESTION)

    assert events(trail)[-1]["stage"] == "generation"


def test_abandoned_stream_is_recorded(trail, backends):
    tokens = chat.orchestrator.generate_answer_stream(QUESTION, [CHUNK])
    next(tokens)
    tokens.close()

    assert events(trail)[-1]["error_type"] == "GeneratorExit"


@pytest.mark.requirement("audit-trail", "Signed-in user")
def test_user_is_recorded_as_digest(trail, backends):
    token = signed_in_user.set({"username": "dr-visser", "roles": "gp"})
    try:
        chat.orchestrator.generate_direct(QUESTION)
    finally:
        signed_in_user.reset(token)

    recorded = events(trail)
    assert {e["user_role"] for e in recorded} == {"gp"} and all(e["user_hash"] for e in recorded)
    assert "visser" not in trail.read_text(encoding="utf-8")


@pytest.mark.requirement("audit-trail", "Switched off")
def test_switched_off(trail, backends, monkeypatch):
    monkeypatch.setenv("AUDIT_TRAIL_ENABLED", "false")

    assert post("/api/v1/qa", {"question": QUESTION}).status_code == 200
    assert not trail.exists()


@pytest.mark.requirement("audit-trail", "Trail cannot be written")
def test_unwritable_trail(trail, backends, monkeypatch):
    trail.write_text("", encoding="utf-8")
    monkeypatch.setenv("AUDIT_TRAIL_PATH", str(trail / "audit.jsonl"))

    assert post("/api/v1/qa", {"question": QUESTION}).status_code == 200
