"""Contract tests for conversational chat.

Scenarios of openspec/specs/question-answering/spec.md (SR-002, SR-004). The app, validation and the query orchestrator
are real; the retrieval and language model ports are faked.
"""

from __future__ import annotations

import itertools
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.query_service.api import chat
from backend.query_service.api.app import app
from backend.query_service.application.query_orchestrator import QueryOrchestrator
from backend.rag_pipeline.core.llm_providers import ModelNotFoundError

CHAT = "/api/v1/chat"
STREAM = "/api/v1/chat/stream"
CHUNK = {"document_name": "leaflet.pdf", "page_number": 2, "similarity_score": 0.9, "text": "One tablet daily."}
CONVERSATION = [
    {"role": "user", "content": "I take ibuprofen."},
    {"role": "assistant", "content": "Noted."},
    {"role": "user", "content": "What is the dose?"},
]
_hosts = itertools.count()


@pytest.fixture
def service():
    retrieval = MagicMock()
    retrieval.retrieve.return_value = [CHUNK]
    llm = MagicMock()
    llm.generate.return_value = "One tablet."
    llm.generate_stream.side_effect = lambda prompt: iter(["One ", "tablet."])
    with patch.object(chat, "orchestrator", QueryOrchestrator(retrieval_service=retrieval, completion_service=llm)):
        client = TestClient(app, client=(f"chat-contract-{next(_hosts)}", 50000))
        yield SimpleNamespace(client=client, retrieval=retrieval, llm=llm)


def events(service, **payload) -> list[dict]:
    response = service.client.post(STREAM, json={"messages": CONVERSATION, **payload})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line.removeprefix("data: ")) for line in response.text.splitlines() if line.startswith("data: ")]


class TestAnswerInConversation:
    @pytest.mark.requirement("question-answering", "Follow-up question")
    def test_follow_up(self, service):
        response = service.client.post(CHAT, json={"messages": CONVERSATION})

        assert response.status_code == 200
        body = response.json()
        assert (body["answer"], body["confidence"], body["chunks_retrieved"]) == ("One tablet.", "high", 1)
        assert body["sources"] == [
            {"document_name": "leaflet.pdf", "page_number": 2, "similarity_score": 0.9, "text_preview": "One tablet daily."}
        ]
        assert service.retrieval.retrieve.call_args.kwargs["query"] == "What is the dose?"
        prompt = service.llm.generate.call_args.args[0]
        assert "I take ibuprofen." in prompt and "One tablet daily." in prompt

    @pytest.mark.requirement("question-answering", "Retrieval settings in conversation")
    @pytest.mark.parametrize("path", [CHAT, STREAM])
    def test_retrieval_settings(self, service, path):
        with patch.object(QueryOrchestrator, "retrieve_relevant_chunks", return_value=[]) as retrieve:
            service.client.post(path, json={"messages": CONVERSATION, "strategy": "hybrid", "params_name": "rag"})

        assert retrieve.call_args.kwargs["strategy"] == "hybrid"
        assert retrieve.call_args.kwargs["params_name"] == "rag"

    @pytest.mark.requirement("question-answering", "Conversation without a question")
    @pytest.mark.parametrize("path", [CHAT, STREAM])
    @pytest.mark.parametrize(
        "messages",
        [[], [{"role": "assistant", "content": "Hello"}], [{"role": "user", "content": "   "}]],
        ids=["none", "not-user", "blank"],
    )
    def test_no_question(self, service, path, messages):
        assert service.client.post(path, json={"messages": messages}).status_code in (400, 422)
        service.retrieval.retrieve.assert_not_called()

    @pytest.mark.requirement("question-answering", "Nothing relevant in conversation")
    def test_nothing_relevant(self, service):
        service.retrieval.retrieve.return_value = []

        body = service.client.post(CHAT, json={"messages": CONVERSATION}).json()

        assert body["answer"].startswith("I couldn't find relevant information")
        assert (body["sources"], body["confidence"]) == ([], "low")
        assert [e["type"] for e in events(service)] == ["answer", "sources", "done"]
        service.llm.generate.assert_not_called()
        service.llm.generate_stream.assert_not_called()

    @pytest.mark.requirement("question-answering", "Chat failure")
    def test_failure(self, service):
        service.retrieval.retrieve.side_effect = ConnectionError("store offline")

        response = service.client.post(CHAT, json={"messages": CONVERSATION})

        assert response.status_code == 500
        assert "internal error" in response.json()["detail"] and "store offline" not in response.text

    @pytest.mark.requirement("question-answering", "Chat failure")
    def test_missing_model(self, service):
        service.llm.generate.side_effect = ModelNotFoundError("tiny-model", "localhost", "model not found")

        response = service.client.post(CHAT, json={"messages": CONVERSATION})

        assert response.status_code == 503
        assert "tiny-model" in response.text and "ollama pull" in response.text


class TestStreamedConversation:
    @pytest.mark.requirement("question-answering", "Streamed answer with sources")
    def test_sources_tokens_done(self, service):
        received = events(service)

        assert [e["type"] for e in received] == ["sources", "token", "token", "done"]
        assert received[0]["sources"][0]["document_name"] == "leaflet.pdf"
        assert "".join(e["content"] for e in received[1:3]) == "One tablet."
        assert "I take ibuprofen." in service.llm.generate_stream.call_args.args[0]

    @pytest.mark.requirement("question-answering", "Provider without streaming")
    @pytest.mark.parametrize("direct", [False, True])
    def test_complete_answer(self, service, direct):
        service.llm.generate_stream.side_effect = NotImplementedError

        received = events(service, direct=direct)

        assert [e["type"] for e in received] == ["sources", "answer", "done"]
        assert received[1]["content"] == "One tablet."

    @pytest.mark.requirement("question-answering", "Direct mode")
    def test_direct(self, service):
        received = events(service, direct=True)

        assert [e["type"] for e in received] == ["sources", "token", "token", "done"]
        assert (received[0]["sources"], received[0]["direct"]) == ([], True)
        prompt = service.llm.generate_stream.call_args.args[0]
        assert "I take ibuprofen." in prompt and "What is the dose?" in prompt
        service.retrieval.retrieve.assert_not_called()

    @pytest.mark.requirement("question-answering", "Failure during a stream")
    @pytest.mark.parametrize(
        ("direct", "broken"), [(False, "retrieval"), (False, "llm"), (True, "llm")], ids=["retrieval", "generation", "direct"]
    )
    def test_failure(self, service, direct, broken):
        if broken == "retrieval":
            service.retrieval.retrieve.side_effect = ConnectionError("backend offline")
        else:
            service.llm.generate_stream.side_effect = ConnectionError("backend offline")

        received = events(service, direct=direct)

        assert [e["type"] for e in received][-2:] == ["error", "done"]
        assert "internal error" in received[-2]["content"] and "backend offline" not in received[-2]["content"]
