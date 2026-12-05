"""Tests for the Query Service adapter layer.

Covers adapters for access_control, audit, privacy_guard, retrieval, and llm.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.audit_trail.infrastructure.audit_store import InMemoryAuditStore
from backend.audit_trail.ports.audit_store import AuditQuery
from backend.query_service.adapters.access_control import AccessControlAdapter
from backend.query_service.adapters.audit import AuditTrailAdapter
from backend.query_service.adapters.llm import LLMCompletionAdapter
from backend.query_service.adapters.privacy_guard import PrivacyGuardAdapter
from backend.query_service.adapters.retrieval import RetrievalAdapter

# ---------------------------------------------------------------------------
# AccessControlAdapter
# ---------------------------------------------------------------------------


class TestAccessControlAdapter:
    @pytest.mark.parametrize(("roles", "allowed"), [("gp", True), ("GP, admin", True), ("admin", False), ("", False), ("x", False)])
    def test_reading_records(self, roles, allowed):
        assert AccessControlAdapter().check_permission(roles, "READ_ALL_RECORDS") is allowed


# ---------------------------------------------------------------------------
# AuditTrailAdapter
# ---------------------------------------------------------------------------


class TestAuditTrailAdapter:
    def test_events_hold_digests_instead_of_texts_and_names(self):
        store = InMemoryAuditStore()
        adapter = AuditTrailAdapter(store)

        adapter.log_query_received("q1", "secret question")
        adapter.log_retrieval("q1", 2, "hybrid", ["jan.pdf", "jan.pdf"])
        adapter.log_answer("q1", "secret answer")

        entries = store.query(AuditQuery())
        assert [e.event for e in entries] == ["question", "retrieval", "answer"]
        assert "secret" not in repr(entries) and "jan.pdf" not in repr(entries)
        assert len(entries[1].document_hashes) == 1

    def test_unwritable_trail_does_not_raise(self, tmp_path, monkeypatch):
        (tmp_path / "file").write_text("x")
        monkeypatch.setenv("AUDIT_TRAIL_PATH", str(tmp_path / "file" / "audit.jsonl"))

        AuditTrailAdapter().log_answer("q1", "answer")


# ---------------------------------------------------------------------------
# PrivacyGuardAdapter
# ---------------------------------------------------------------------------


class TestPrivacyGuardAdapter:
    def test_sanitize_clean_text(self):
        adapter = PrivacyGuardAdapter()
        sanitized, meta = adapter.sanitize("What is diabetes?")
        assert sanitized == "What is diabetes?"
        assert meta["pii_detected"] == 0

    def test_is_cloud_safe_clean(self):
        adapter = PrivacyGuardAdapter()
        safe, meta = adapter.is_cloud_safe("What is diabetes?")
        assert safe is True
        assert meta["pii_found"] == 0


# ---------------------------------------------------------------------------
# RetrievalAdapter
# ---------------------------------------------------------------------------


class TestRetrievalAdapter:
    def test_init_sets_config(self):
        adapter = RetrievalAdapter(strategy="dense", model_name="test-model", persist_dir="/tmp/test")
        assert adapter._config["strategy"] == "dense"
        assert adapter._config["model_name"] == "test-model"

    @patch("backend.query_service.adapters.retrieval.create_retrieval_service")
    def test_get_service_creates_service(self, mock_create):
        mock_create.return_value = "mock_service"
        adapter = RetrievalAdapter(persist_dir="/tmp/test")
        service = adapter._get_service(strategy="dense")
        assert service == "mock_service"
        mock_create.assert_called_once()
        assert mock_create.call_args[1]["strategy"] == "dense"

    @patch("backend.query_service.adapters.retrieval.create_retrieval_service")
    def test_get_service_with_strategy_override(self, mock_create):
        mock_create.return_value = "mock_service"
        adapter = RetrievalAdapter(persist_dir="/tmp/test")
        service = adapter._get_service(strategy="hybrid")
        assert service == "mock_service"
        assert mock_create.call_args[1]["strategy"] == "hybrid"

    @patch("backend.query_service.adapters.retrieval.create_retrieval_service")
    def test_retrieve_delegates(self, mock_create):
        mock_service = MagicMock()
        mock_service.retrieve.return_value = [{"text": "result"}]
        mock_create.return_value = mock_service

        adapter = RetrievalAdapter(persist_dir="/tmp/test")
        results = adapter.retrieve("test query", top_k=3)
        assert len(results) == 1
        mock_service.retrieve.assert_called_with(query="test query", top_k=3, similarity_threshold=0.0)


# ---------------------------------------------------------------------------
# LLMCompletionAdapter
# ---------------------------------------------------------------------------


class TestLLMCompletionAdapter:
    def test_generate_delegates(self):
        mock_service = MagicMock()
        mock_service.generate.return_value = "hello"
        adapter = LLMCompletionAdapter(completion_service=mock_service)
        result = adapter.generate("prompt")
        assert result == "hello"

    def test_generate_stream_delegates(self):
        mock_service = MagicMock()
        mock_service.generate_stream.return_value = iter(["hello", " world"])
        adapter = LLMCompletionAdapter(completion_service=mock_service)
        result = list(adapter.generate_stream("prompt"))
        assert result == ["hello", " world"]

    @pytest.mark.asyncio
    async def test_health_check_delegates(self):
        mock_service = AsyncMock()
        mock_service.health_check = AsyncMock(return_value=True)
        adapter = LLMCompletionAdapter(completion_service=mock_service)
        result = await adapter.health_check()
        assert result is True

    def test_provider_property(self):
        mock_service = MagicMock()
        mock_service.provider = "test_provider"
        adapter = LLMCompletionAdapter(completion_service=mock_service)
        assert adapter.provider == "test_provider"

    def test_init_with_provider(self):
        mock_provider = MagicMock()
        adapter = LLMCompletionAdapter(provider=mock_provider)
        assert adapter._service is not None

    @patch("backend.llm_gateway.infrastructure.provider_factory.get_llm_provider_from_env")
    def test_init_no_args(self, mock_get):
        mock_provider = MagicMock()
        mock_get.return_value = mock_provider
        adapter = LLMCompletionAdapter()
        assert adapter._service is not None
        mock_get.assert_called_once()
