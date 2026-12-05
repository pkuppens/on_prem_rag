"""Interface tests for the query service health endpoints.

Each test class verifies one requirement of openspec/specs/health-readiness/spec.md (SR-008); each docstring names the
scenario, and the requirement marker traces the test to it. The vector store and the LLM provider are faked; the app,
routing and error handlers are real.
"""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.query_service.api.app import app

client = TestClient(app)

_HEALTH = "backend.query_service.api.health"


@contextmanager
def dependencies(*, store_error: str | None = None, llm_healthy: bool = True, llm_config_error: str | None = None):
    """Fake the vector store and the LLM provider behind the health routes."""
    config = MagicMock()
    config.backend_model_pair = "test-backend"
    provider = MagicMock()
    provider.health_check = AsyncMock(return_value=llm_healthy)
    with (
        patch(f"{_HEALTH}.get_vector_store_manager", side_effect=RuntimeError(store_error) if store_error else None),
        patch(
            f"{_HEALTH}.get_llm_config",
            side_effect=ValueError(llm_config_error) if llm_config_error else None,
            return_value=config,
        ),
        patch(f"{_HEALTH}.get_llm_provider_from_env", return_value=provider),
    ):
        yield


class TestLivenessWithoutDependencyChecks:
    @pytest.mark.requirement("health-readiness", "Root liveness")
    def test_root_liveness(self):
        """Scenario: Root liveness."""
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

    @pytest.mark.requirement("health-readiness", "Liveness while dependencies are down")
    @pytest.mark.parametrize("path", ["/health", "/api/v1/health", "/api/v1/health?deep=false"])
    def test_liveness_while_dependencies_are_down(self, path):
        """Scenario: Liveness while dependencies are down."""
        with dependencies(store_error="store down", llm_config_error="no config"):
            response = client.get(path)
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


class TestDeepHealthRollup:
    def _deep(self, **faults) -> dict:
        with dependencies(**faults):
            response = client.get("/api/v1/health?deep=true")
        assert response.status_code == 200
        return response.json()

    @pytest.mark.requirement("health-readiness", "All components healthy")
    def test_all_components_healthy(self):
        """Scenario: All components healthy."""
        data = self._deep()
        assert data["status"] == "ok"
        assert set(data["components"]) == {"database", "llm", "vector", "auth", "websocket"}
        assert data["components"]["llm"] == {"status": "ok", "backend": "test-backend"}

    @pytest.mark.requirement("health-readiness", "LLM provider unhealthy")
    def test_llm_provider_unhealthy(self):
        """Scenario: LLM provider unhealthy."""
        data = self._deep(llm_healthy=False)
        assert data["status"] == "degraded"
        assert data["components"]["llm"]["status"] == "error"

    @pytest.mark.requirement("health-readiness", "Vector store unavailable")
    def test_vector_store_unavailable(self):
        """Scenario: Vector store unavailable."""
        data = self._deep(store_error="store down")
        assert data["status"] == "degraded"
        for component in ("database", "vector"):
            assert data["components"][component] == {"status": "error", "detail": "store down"}

    @pytest.mark.requirement("health-readiness", "Invalid LLM configuration")
    def test_invalid_llm_configuration(self):
        """Scenario: Invalid LLM configuration."""
        data = self._deep(llm_config_error="unknown backend")
        assert data["status"] == "degraded"
        assert data["components"]["llm"] == {"status": "error", "detail": "unknown backend"}


class TestComponentReadiness:
    @pytest.mark.requirement("health-readiness", "Vector store available")
    @pytest.mark.parametrize("component", ["database", "vector"])
    def test_vector_store_available(self, component):
        """Scenario: Vector store available."""
        with dependencies():
            response = client.get(f"/api/v1/health/{component}")
        assert response.status_code == 200

    @pytest.mark.requirement("health-readiness", "Vector store not available")
    @pytest.mark.parametrize("component", ["database", "vector"])
    def test_vector_store_not_available(self, component):
        """Scenario: Vector store not available."""
        with dependencies(store_error="store down"):
            response = client.get(f"/api/v1/health/{component}")
        assert response.status_code == 503
        assert response.headers["content-type"] == "application/problem+json"
        assert "store down" in response.json()["detail"]

    @pytest.mark.requirement("health-readiness", "LLM provider ready")
    def test_llm_provider_ready(self):
        """Scenario: LLM provider ready."""
        with dependencies():
            response = client.get("/api/v1/health/llm")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "backend": "test-backend"}

    @pytest.mark.requirement("health-readiness", "LLM provider not ready")
    @pytest.mark.parametrize(
        ("faults", "reason"),
        [({"llm_healthy": False}, "not healthy"), ({"llm_config_error": "unknown backend"}, "unknown backend")],
    )
    def test_llm_provider_not_ready(self, faults, reason):
        """Scenario: LLM provider not ready."""
        with dependencies(**faults):
            response = client.get("/api/v1/health/llm")
        assert response.status_code == 503
        assert response.headers["content-type"] == "application/problem+json"
        assert reason in response.json()["detail"]


class TestAuthAndWebsocketComponentsAreNotProbed:
    @pytest.mark.requirement("health-readiness", "Placeholder components")
    @pytest.mark.parametrize("component", ["auth", "websocket"])
    def test_placeholder_components(self, component):
        """Scenario: Placeholder components."""
        with dependencies(store_error="store down", llm_config_error="no config"):
            response = client.get(f"/api/v1/health/{component}")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
