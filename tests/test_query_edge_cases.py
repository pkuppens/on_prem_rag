"""Edge-case tests for query service modules to close coverage gaps."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.query_service.api.app import app

client = TestClient(app)


# ---------------------------------------------------------------------------
# Health API — deep component exceptions
# ---------------------------------------------------------------------------


def _mock_llm_config():
    cfg = MagicMock()
    cfg.backend_model_pair = "test-backend"
    return cfg


def test_health_v1_deep_database_error():
    with patch("backend.query_service.api.health.get_vector_store_manager", side_effect=RuntimeError("db down")):
        response = client.get("/api/v1/health?deep=true")
    assert response.status_code == 200
    data = response.json()
    assert data["components"]["database"]["status"] == "error"
    assert data["status"] == "degraded"


def test_health_v1_deep_llm_exception():
    with (
        patch("backend.query_service.api.health.get_vector_store_manager"),
        patch("backend.query_service.api.health.get_llm_config", _mock_llm_config),
        patch("backend.query_service.api.health.get_llm_provider_from_env", side_effect=RuntimeError("llm down")),
    ):
        response = client.get("/api/v1/health?deep=true")
    assert response.status_code == 200
    data = response.json()
    assert data["components"]["llm"]["status"] == "error"


def test_health_v1_deep_vector_store_error():
    call_count = 0

    def vsm_side_effect():
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return MagicMock()
        raise RuntimeError("vector down")

    with (
        patch("backend.query_service.api.health.get_vector_store_manager", side_effect=vsm_side_effect),
        patch("backend.query_service.api.health.get_llm_config", _mock_llm_config),
        patch("backend.query_service.api.health.get_llm_provider_from_env") as mock_provider,
    ):
        mock_llm = mock_provider.return_value
        mock_llm.health_check = AsyncMock(return_value=True)
        response = client.get("/api/v1/health?deep=true")
    assert response.status_code == 200
    data = response.json()
    assert data["components"]["vector"]["status"] == "error"


def test_health_llm_config_error():
    with patch("backend.query_service.api.health.get_llm_config", side_effect=ValueError("bad config")):
        response = client.get("/api/v1/health/llm")
    assert response.status_code == 503
    assert "config error" in response.json()["detail"]


# ---------------------------------------------------------------------------
# Metrics — index chunk count failure
# ---------------------------------------------------------------------------


def test_metrics_index_chunk_failure():
    with patch("backend.retrieval.infrastructure.vector_store_config.VectorStoreConfig", side_effect=RuntimeError("fail")):
        response = client.get("/metrics")
    assert response.status_code == 200
    data = response.json()
    assert data["index_chunks"] == 0
