"""Contract tests for the medical persona of the chat routes.

Scenarios of openspec/specs/question-answering/spec.md. The app, prompt building and redaction are real; retrieval and
the language model are faked, so these tests show what the model is told, not what it answers.
"""

from __future__ import annotations

import itertools
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.query_service.adapters.privacy_guard import redact_for_cloud
from backend.query_service.api import chat
from backend.query_service.api.app import app
from backend.query_service.application.prompt_builder import PromptBuilder, chat_persona
from backend.query_service.application.query_orchestrator import QueryOrchestrator

CHUNK = {"document_name": "leaflet.pdf", "page_number": 2, "similarity_score": 0.9, "text": "One tablet daily."}
_clients = itertools.count()


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setenv("CHAT_PERSONA", "medical")
    retrieval, llm = MagicMock(), MagicMock()
    retrieval.retrieve.return_value = [CHUNK]
    llm.generate.return_value = "Scripted."
    llm.generate_stream.side_effect = lambda prompt: iter(["Scripted."])
    orchestrator = QueryOrchestrator(
        retrieval_service=retrieval,
        completion_service=llm,
        prompt_builder=PromptBuilder(conversational=True),
        prompt_filter=redact_for_cloud,
    )
    monkeypatch.setattr(chat, "orchestrator", orchestrator)
    client = TestClient(app, client=(f"medical-chat-{next(_clients)}", 50000))
    return SimpleNamespace(client=client, retrieval=retrieval, llm=llm)


def post(service, text: str, path: str = "/api/v1/chat", **extra):
    return service.client.post(path, json={"messages": [{"role": "user", "content": text}], **extra})


@pytest.mark.requirement("question-answering", "Answer from sources only")
def test_sources_only(service):
    post(service, "What is the dose of drug X?")

    prompt = service.llm.generate.call_args.args[0]
    assert "Answer only from the context below" in prompt
    assert "say that you do not know and do not guess" in prompt


@pytest.mark.requirement("question-answering", "Urgent symptoms")
def test_urgent_symptoms(service):
    post(service, "I have crushing chest pain.", "/api/v1/chat/stream")

    prompt = service.llm.generate_stream.call_args.args[0]
    assert "emergency number (112)" in prompt and "contact a clinician" in prompt


@pytest.mark.requirement("question-answering", "Urgent advice without sources")
def test_nothing_retrieved(service):
    service.retrieval.retrieve.return_value = []

    answer = post(service, "I have crushing chest pain.").json()["answer"]
    stream = post(service, "I have crushing chest pain.", "/api/v1/chat/stream").text
    events = [json.loads(line.removeprefix("data: ")) for line in stream.splitlines() if line.startswith("data: ")]

    assert "call the emergency number (112)" in answer
    assert events[0]["content"] == answer
    service.llm.generate.assert_not_called()


@pytest.mark.requirement("question-answering", "Identifiers in a question")
def test_identifiers_redacted(service, monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "openai")

    post(service, "Mevrouw Jansen reports BSN 123456782. What now?")

    prompt = service.llm.generate.call_args.args[0]
    assert "Jansen" not in prompt and "123456782" not in prompt


@pytest.mark.requirement("question-answering", "No direct answers")
def test_no_direct_mode(service):
    assert post(service, "Hello", "/api/v1/chat/stream", direct=True).status_code == 400
    service.llm.generate_stream.assert_not_called()


@pytest.mark.requirement("question-answering", "Unknown persona")
def test_unknown_persona(monkeypatch):
    monkeypatch.setenv("CHAT_PERSONA", "medcial")

    with pytest.raises(ValueError, match="CHAT_PERSONA"):
        chat_persona()


def test_default_persona_and_questions_keep_the_general_prompt(monkeypatch):
    monkeypatch.delenv("CHAT_PERSONA", raising=False)
    general = PromptBuilder(conversational=True).build_qa_prompt("q", [CHUNK])
    monkeypatch.setenv("CHAT_PERSONA", "medical")

    assert general == PromptBuilder().build_qa_prompt("q", [CHUNK])
    assert general.startswith(PromptBuilder.SYSTEM_TEMPLATE)
