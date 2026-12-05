"""Contract tests for LLM backend selection and calls.

Scenarios of openspec/specs/llm-gateway/spec.md (SR-006, SR-009). Configuration and the provider are real; the transport
(LiteLLM and the HTTP client) is faked, so nothing leaves the process.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import litellm
import pytest
from fastapi.testclient import TestClient

from backend.llm_gateway.domain.value_objects import ModelNotFoundError
from backend.llm_gateway.infrastructure.config import BACKEND_TO_PREFIX, check_data_sovereignty, get_llm_config
from backend.llm_gateway.infrastructure.litellm_provider import LiteLLMProvider
from backend.llm_gateway.infrastructure.provider_factory import get_llm_provider_from_env
from backend.query_service.adapters.llm import LLMCompletionAdapter
from backend.query_service.api import ask
from backend.query_service.api.app import app
from backend.query_service.application.query_orchestrator import QueryOrchestrator

SETTINGS = ["LLM_BACKEND", "LLM_MODEL", "OLLAMA_MODEL", "OLLAMA_BASE_URL", "LLM_MODEL_OPENAI", "DATA_SOVEREIGNTY_MODE"]


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch):
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)


def answer(content: str | None):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def piece(content: str | None):
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=content))])


class TestConfiguration:
    @pytest.mark.requirement("llm-gateway", "Default is local")
    def test_default_is_local_ollama(self):
        provider = get_llm_provider_from_env()

        assert (provider.model, provider.api_base) == ("ollama/mistral", "http://localhost:11434")

    @pytest.mark.requirement("llm-gateway", "Model precedence")
    def test_global_model_setting_wins(self, monkeypatch):
        monkeypatch.setenv("LLM_BACKEND", "openai")
        monkeypatch.setenv("LLM_MODEL_OPENAI", "backend-model")
        assert get_llm_config().litellm_model == "openai/backend-model"

        monkeypatch.setenv("LLM_MODEL", "global-model")

        assert get_llm_config().litellm_model == "openai/global-model"

    @pytest.mark.requirement("llm-gateway", "Unknown backend")
    def test_unknown_backend(self, monkeypatch):
        monkeypatch.setenv("LLM_BACKEND", "magic")

        with pytest.raises(ValueError, match="Unknown LLM_BACKEND 'magic'.*ollama"):
            get_llm_provider_from_env()


class TestCompletion:
    @pytest.mark.requirement("llm-gateway", "Complete answer")
    def test_prompt_goes_to_the_configured_model_and_server(self):
        with patch("litellm.completion", return_value=answer("  One tablet.  ")) as completion:
            result = LiteLLMProvider("ollama/mistral", api_base="http://gpu-box:11434").generate_answer("Dose?")

        assert result == "One tablet."
        completion.assert_called_once_with(
            model="ollama/mistral",
            messages=[{"role": "user", "content": "Dose?"}],
            stream=False,
            api_base="http://gpu-box:11434",
        )

    @pytest.mark.requirement("llm-gateway", "Streamed answer")
    def test_pieces_are_passed_on_in_order(self):
        stream = [piece("One "), piece(None), SimpleNamespace(choices=[]), piece("tablet.")]
        with patch("litellm.completion", return_value=iter(stream)) as completion:
            pieces = list(LiteLLMProvider("openai/model").generate_answer_stream("Dose?"))

        assert pieces == ["One ", "tablet."]
        assert completion.call_args.kwargs["stream"] is True
        assert "api_base" not in completion.call_args.kwargs

    @pytest.mark.requirement("llm-gateway", "Backend failure")
    @pytest.mark.parametrize(
        "behaviour",
        [{"side_effect": ConnectionError("refused")}, {"return_value": SimpleNamespace(choices=[])}],
        ids=["error", "no-answer"],
    )
    def test_failure(self, behaviour):
        with patch("litellm.completion", **behaviour), pytest.raises(RuntimeError, match="LiteLLM completion failed"):
            LiteLLMProvider("ollama/mistral").generate_answer("Dose?")

    @pytest.mark.requirement("llm-gateway", "Backend failure")
    def test_stream_failure(self):
        with patch("litellm.completion", side_effect=ConnectionError("refused")), pytest.raises(RuntimeError, match="refused"):
            list(LiteLLMProvider("ollama/mistral").generate_answer_stream("Dose?"))


class TestMissingModel:
    MISSING = litellm.exceptions.NotFoundError(
        message='OllamaException - {"error":"model tiny not found"}', model="tiny", llm_provider="ollama"
    )

    @pytest.mark.requirement("llm-gateway", "Model not installed")
    @pytest.mark.parametrize("stream", [False, True])
    def test_names_the_model(self, stream):
        provider = LiteLLMProvider("ollama/tiny", api_base="http://gpu-box:11434")

        with patch("litellm.completion", side_effect=self.MISSING), pytest.raises(ModelNotFoundError) as raised:
            list(provider.generate_answer_stream("Dose?")) if stream else provider.generate_answer("Dose?")

        assert (raised.value.model_name, raised.value.host) == ("tiny", "http://gpu-box:11434")

    @pytest.mark.requirement("llm-gateway", "Model not installed")
    def test_question_gets_503_with_remediation(self):
        retrieval = MagicMock()
        retrieval.retrieve.return_value = [{"document_name": "a.pdf", "similarity_score": 0.9, "text": "text"}]
        completion = LLMCompletionAdapter(provider=LiteLLMProvider("ollama/tiny"))
        orchestrator = QueryOrchestrator(retrieval_service=retrieval, completion_service=completion)

        with patch.object(ask, "orchestrator", orchestrator), patch("litellm.completion", side_effect=self.MISSING):
            response = TestClient(app, client=("llm-missing-model", 50000)).post("/api/v1/qa", json={"question": "Dose?"})

        assert response.status_code == 503
        assert "ollama pull tiny" in response.text


class TestHealthCheck:
    @pytest.mark.requirement("llm-gateway", "Server with a base address")
    @pytest.mark.parametrize(("status", "healthy"), [(200, True), (500, False), (None, False)])
    async def test_server_is_asked_for_its_models(self, status, healthy):
        requested = []

        async def get(client, url, **kwargs):
            requested.append(url)
            if status is None:
                raise httpx.ConnectError("refused")
            return httpx.Response(status)

        with patch.object(httpx.AsyncClient, "get", get), patch("litellm.completion") as completion:
            result = await LiteLLMProvider("ollama/mistral", api_base="http://gpu-box:11434/").health_check()

        assert result is healthy
        assert requested == ["http://gpu-box:11434/api/tags"]
        completion.assert_not_called()

    @pytest.mark.requirement("llm-gateway", "Hosted backend")
    @pytest.mark.parametrize(("behaviour", "healthy"), [({}, True), ({"side_effect": ConnectionError()}, False)])
    async def test_hosted_backend_completes_one_token(self, behaviour, healthy):
        with patch("litellm.completion", **behaviour) as completion:
            result = await LiteLLMProvider("openai/model").health_check()

        assert result is healthy
        assert completion.call_args.kwargs["max_tokens"] == 1


class TestStrictDataSovereignty:
    @pytest.mark.requirement("llm-gateway", "External backend refused")
    @pytest.mark.parametrize("backend", ["openai", "anthropic", "azure", "gemini", "huggingface"])
    def test_external_backend(self, monkeypatch, backend):
        monkeypatch.setenv("DATA_SOVEREIGNTY_MODE", "strict")
        monkeypatch.setenv("LLM_BACKEND", backend)

        with pytest.raises(RuntimeError, match="DATA_SOVEREIGNTY_MODE=strict"):
            check_data_sovereignty()

    @pytest.mark.requirement("llm-gateway", "Local backend allowed")
    def test_local_backend(self, monkeypatch):
        monkeypatch.setenv("DATA_SOVEREIGNTY_MODE", "strict")

        check_data_sovereignty()

    @pytest.mark.requirement("llm-gateway", "Strict mode off")
    @pytest.mark.parametrize("backend", sorted(BACKEND_TO_PREFIX))
    def test_permissive_mode(self, monkeypatch, backend):
        monkeypatch.setenv("LLM_BACKEND", backend)

        check_data_sovereignty()
