"""Tests for query API routes in the RAG pipeline."""

from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.query_service.api.app import app

client = TestClient(app)


def test_query_documents_delegates_to_query_service():
    """As a user I want to query documents, so I can find relevant chunks.
    Technical: route delegates to QueryService, not core.embeddings directly.
    """
    mock_results = {"results": [{"text": "chunk1", "score": 0.9}]}
    with patch("backend.query_service.api.query.query_service") as mock_service:
        mock_service.query.return_value = mock_results
        response = client.post("/api/v1/retrieval/chunks", json={"query": "test query"})
    assert response.status_code == 200
    assert response.json() == mock_results
    mock_service.query.assert_called_once()


def test_query_documents_empty_query_returns_400():
    """As a user I want clear validation errors, so I know when my query is invalid.
    Technical: empty query string returns 400.
    """
    response = client.post("/api/v1/retrieval/chunks", json={"query": ""})
    assert response.status_code == 400
    assert response.json()["detail"] == "Query must not be empty"


def test_query_service_error_returns_500():
    """As a user I want proper error responses, so I can handle failures gracefully.
    Technical: QueryService exception propagates as 500.
    """
    with patch("backend.query_service.api.query.query_service") as mock_service:
        mock_service.query.side_effect = RuntimeError("vector store unavailable")
        response = client.post("/api/v1/retrieval/chunks", json={"query": "test query"})
    assert response.status_code == 500
