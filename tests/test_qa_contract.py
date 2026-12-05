"""Contract tests for ``POST /api/v1/qa`` (#304).

Scenarios of openspec/specs/question-answering/spec.md (SR-002, SR-004). The app, middleware, validation and the query
orchestrator are real; the retrieval and language model ports are faked.
"""

from __future__ import annotations

import itertools
from collections.abc import Generator
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.query_service.api import ask
from backend.query_service.api.app import app
from backend.query_service.application.query_orchestrator import QueryOrchestrator
from backend.query_service.ports.llm_gateway import ICompletionService
from backend.query_service.ports.retrieval import IRetrievalService
from backend.rag_pipeline.core.llm_providers import ModelNotFoundError

_hosts = itertools.count()


def chunk(document: str, page: int, score: float, text: str) -> dict[str, Any]:
    return {"document_name": document, "page_number": page, "similarity_score": score, "text": text}


class FakeRetrieval(IRetrievalService):
    def __init__(self, chunks: list[dict[str, Any]] | None = None, error: Exception | None = None) -> None:
        self.chunks = chunks or []
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def retrieve(self, query: str, top_k: int = 5, similarity_threshold: float = 0.0, strategy: str | None = None):
        self.calls.append({"query": query, "top_k": top_k, "similarity_threshold": similarity_threshold, "strategy": strategy})
        if self.error:
            raise self.error
        return self.chunks


class FakeCompletion(ICompletionService):
    def __init__(self, answer: str = "Take one tablet daily.", error: Exception | None = None) -> None:
        self.answer = answer
        self.error = error
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.answer

    def generate_stream(self, prompt: str) -> Generator[str, None, None]:
        yield self.generate(prompt)

    async def health_check(self) -> bool:
        return True


def new_client() -> TestClient:
    """A client with its own address, so the rate limit of one test does not affect another."""
    return TestClient(app, client=(f"qa-contract-{next(_hosts)}", 50000))


def post(payload: dict[str, Any], retrieval: FakeRetrieval, completion: FakeCompletion | None = None):
    orchestrator = QueryOrchestrator(retrieval_service=retrieval, completion_service=completion or FakeCompletion())
    with patch.object(ask, "orchestrator", orchestrator):
        return new_client().post("/api/v1/qa", json=payload)


CHUNKS = [
    chunk("leaflet.pdf", 3, 0.9, "Dosage: one tablet daily."),
    chunk("guideline.pdf", 12, 0.7, "Do not exceed one tablet per day."),
]


class TestAnswerWithSources:
    @pytest.mark.requirement("question-answering", "Question with matching chunks")
    def test_answer_is_generated_from_the_chunks(self):
        completion = FakeCompletion()

        response = post({"question": "What is the dose?"}, FakeRetrieval(CHUNKS), completion)

        assert response.status_code == 200
        assert response.json()["answer"] == "Take one tablet daily."
        assert response.json()["chunks_retrieved"] == 2
        assert response.json()["average_similarity"] == pytest.approx(0.8)
        (prompt,) = completion.prompts
        for expected in ("What is the dose?", "leaflet.pdf", CHUNKS[0]["text"], "guideline.pdf", CHUNKS[1]["text"]):
            assert expected in prompt

    @pytest.mark.requirement("question-answering", "Sources identify the passages")
    def test_sources_follow_the_retrieved_chunks(self):
        response = post({"question": "What is the dose?"}, FakeRetrieval(CHUNKS))

        assert response.json()["sources"] == [
            {
                "document_name": c["document_name"],
                "page_number": c["page_number"],
                "similarity_score": c["similarity_score"],
                "text_preview": c["text"],
            }
            for c in CHUNKS
        ]

    @pytest.mark.requirement("question-answering", "Long passage is shortened")
    def test_preview_is_cut_at_200_characters(self):
        response = post({"question": "q"}, FakeRetrieval([chunk("long.pdf", 1, 0.9, "x" * 201)]))

        assert response.json()["sources"][0]["text_preview"] == "x" * 200 + "..."

    @pytest.mark.requirement("question-answering", "Confidence follows similarity")
    @pytest.mark.parametrize(("score", "label"), [(0.81, "high"), (0.8, "medium"), (0.61, "medium"), (0.6, "low")])
    def test_confidence_label(self, score, label):
        response = post({"question": "q"}, FakeRetrieval([chunk("a.pdf", 1, score, "text")]))

        assert response.json()["confidence"] == label

    @pytest.mark.requirement("question-answering", "No matching chunks")
    def test_no_chunks_means_no_generation(self):
        completion = FakeCompletion()

        response = post({"question": "q"}, FakeRetrieval([]), completion)

        assert response.status_code == 200
        body = response.json()
        assert body["answer"] == "I couldn't find relevant information to answer your question."
        assert (body["sources"], body["confidence"], body["chunks_retrieved"]) == ([], "low", 0)
        assert completion.prompts == []


class TestRetrievalSettings:
    @pytest.mark.requirement("question-answering", "Settings reach retrieval")
    def test_settings_are_passed_on(self):
        retrieval = FakeRetrieval(CHUNKS)

        post({"question": "q", "top_k": 20, "similarity_threshold": 0.25, "strategy": " Hybrid "}, retrieval)

        assert retrieval.calls == [{"query": "q", "top_k": 20, "similarity_threshold": 0.25, "strategy": "hybrid"}]

    @pytest.mark.requirement("question-answering", "Default strategy")
    def test_default_strategy_comes_from_the_setting(self, monkeypatch):
        monkeypatch.setenv("RETRIEVAL_STRATEGY", "sparse")
        retrieval = FakeRetrieval(CHUNKS)

        post({"question": "q"}, retrieval)

        assert retrieval.calls[0]["strategy"] == "sparse"

    @pytest.mark.requirement("question-answering", "Invalid request")
    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"question": ""},
            {"question": "q", "top_k": 0},
            {"question": "q", "top_k": 21},
            {"question": "q", "similarity_threshold": 1.1},
            {"question": "q", "strategy": "magic"},
        ],
    )
    def test_invalid_request_is_rejected(self, payload):
        retrieval = FakeRetrieval(CHUNKS)

        response = post(payload, retrieval)

        assert response.status_code == 422
        assert response.headers["content-type"] == "application/problem+json"
        assert retrieval.calls == []

    @pytest.mark.requirement("question-answering", "Blank question")
    def test_blank_question_is_rejected(self):
        response = post({"question": "   "}, FakeRetrieval(CHUNKS))

        assert response.status_code == 400
        assert response.headers["content-type"] == "application/problem+json"


class TestFailures:
    @pytest.mark.requirement("question-answering", "Retrieval or generation fails")
    @pytest.mark.parametrize(
        ("retrieval", "completion"),
        [
            (FakeRetrieval(error=ConnectionError("store down")), FakeCompletion()),
            (FakeRetrieval(CHUNKS), FakeCompletion(error=ConnectionError("store down"))),
        ],
        ids=["retrieval", "generation"],
    )
    def test_backend_failure(self, retrieval, completion):
        response = post({"question": "q"}, retrieval, completion)

        assert response.status_code == 500
        assert response.headers["content-type"] == "application/problem+json"
        assert "internal error" in response.json()["detail"] and "store down" not in response.text
        assert "answer" not in response.json()

    @pytest.mark.requirement("question-answering", "Model not installed")
    def test_missing_model(self):
        error = ModelNotFoundError(model_name="mistral", host="http://localhost:11434", raw_error="model not found")

        response = post({"question": "q"}, FakeRetrieval(CHUNKS), FakeCompletion(error=error))

        assert response.status_code == 503
        detail = response.json()["detail"]
        assert detail["model"] == "mistral"
        assert "ollama pull mistral" in detail["remediation"][0]

    @pytest.mark.requirement("question-answering", "Too many requests")
    def test_rate_limit_per_client(self):
        orchestrator = QueryOrchestrator(retrieval_service=FakeRetrieval([]), completion_service=FakeCompletion())
        client = new_client()
        with patch.object(ask, "orchestrator", orchestrator):
            statuses = [client.post("/api/v1/qa", json={"question": "q"}).status_code for _ in range(121)]
            blocked = client.post("/api/v1/qa", json={"question": "q"})
            other = new_client().post("/api/v1/qa", json={"question": "q"})

        assert statuses == [200] * 120 + [429]
        assert blocked.headers["retry-after"] == "60"
        assert other.status_code == 200
