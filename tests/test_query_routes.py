"""Tests for query API routes in the RAG pipeline."""

from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.query_service.api.app import app

client = TestClient(app)


def test_query_documents_delegates_to_retrieval_service():
    """As a user I want to query documents, so I can find relevant chunks.
    Technical: the route asks the retrieval context for a dense search and returns the best chunk as primary result.
    """
    chunks = [{"text": "chunk1", "similarity_score": 0.9}, {"text": "chunk2", "similarity_score": 0.5}]
    with patch("backend.query_service.api.query.create_retrieval_service") as create:
        create.return_value.retrieve.return_value = chunks
        response = client.post("/api/v1/retrieval/chunks", json={"query": "test query", "top_k": 2})
    assert response.status_code == 200
    assert response.json() == {"primary_result": "chunk1", "all_results": chunks}
    assert create.call_args.kwargs["strategy"] == "dense"
    create.return_value.retrieve.assert_called_once_with("test query", top_k=2)


def test_query_documents_empty_query_returns_400():
    """As a user I want clear validation errors, so I know when my query is invalid.
    Technical: empty query string returns 400.
    """
    response = client.post("/api/v1/retrieval/chunks", json={"query": ""})
    assert response.status_code == 400
    assert response.json()["detail"] == "Query must not be empty"


def test_query_service_error_returns_500():
    """As a user I want proper error responses, so I can handle failures gracefully.
    Technical: a retrieval failure becomes a 500.
    """
    with patch("backend.query_service.api.query.create_retrieval_service") as create:
        create.return_value.retrieve.side_effect = RuntimeError("vector store unavailable")
        response = client.post("/api/v1/retrieval/chunks", json={"query": "test query"})
    assert response.status_code == 500
