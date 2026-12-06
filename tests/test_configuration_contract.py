"""Contract tests for configuration.

Scenarios of openspec/specs/configuration/spec.md (SR-006, SSR-VEC-003).
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.query_service.api.app import app
from backend.rag_pipeline.config.parameter_sets import (
    DEFAULT_PARAM_SET_NAME,
    PARAMETER_SETS,
    available_param_sets,
    get_param_set,
)
from backend.retrieval.infrastructure.vector_store_config import VectorStoreConfig

STORE_SETTINGS = ["CHROMA_HOST", "CHROMA_PORT", "CHROMA_PERSIST_DIR", "PERSIST_DIRECTORY", "CHROMA_COLLECTION"]


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch):
    for name in STORE_SETTINGS:
        monkeypatch.delenv(name, raising=False)


class TestParameterSets:
    @pytest.mark.requirement("configuration", "Sets are listed")
    def test_listing(self):
        body = TestClient(app, client=("configuration", 50000)).get("/api/v1/parameter-sets").json()

        assert body["default"] == DEFAULT_PARAM_SET_NAME
        assert set(body["sets"]) == set(PARAMETER_SETS)
        for described in body["sets"].values():
            assert set(described) == {"chunking", "embedding", "llm", "retrieval"}

    @pytest.mark.requirement("configuration", "Every offered set is valid")
    @pytest.mark.parametrize("name", sorted(PARAMETER_SETS))
    def test_offered_sets_are_valid(self, name):
        assert PARAMETER_SETS[name].validate() == []

    @pytest.mark.requirement("configuration", "Invalid values")
    def test_each_invalid_value_is_named(self):
        params = copy.deepcopy(PARAMETER_SETS[DEFAULT_PARAM_SET_NAME])
        params.chunking.chunk_overlap = params.chunking.chunk_size
        params.embedding.model_name = ""
        params.llm.temperature = 2
        params.llm.max_tokens = 0
        params.retrieval.top_k = 0
        params.retrieval.strategy = "magic"
        params.retrieval.mmr_lambda = -1

        errors = "\n".join(params.validate())

        for name in ("chunk_overlap", "model_name", "temperature", "max_tokens", "top_k", "strategy", "mmr_lambda"):
            assert name in errors

    @pytest.mark.requirement("configuration", "Unknown name")
    def test_unknown_name(self):
        assert get_param_set("no-such-set") is PARAMETER_SETS[DEFAULT_PARAM_SET_NAME]


class TestVectorStoreLocation:
    @pytest.mark.requirement("configuration", "Defaults")
    def test_defaults(self):
        config = VectorStoreConfig()

        assert (config.host, config.port) == (None, None)
        assert (config.persist_directory, config.collection_name) == (Path("data/chroma"), "documents")

    @pytest.mark.requirement("configuration", "Overrides")
    def test_overrides_are_read_each_time(self, monkeypatch):
        VectorStoreConfig()
        monkeypatch.setenv("CHROMA_HOST", "chroma")
        monkeypatch.setenv("CHROMA_PORT", "8000")
        monkeypatch.setenv("CHROMA_PERSIST_DIR", "/srv/vectors")
        monkeypatch.setenv("CHROMA_COLLECTION", "leaflets")

        config = VectorStoreConfig()

        assert (config.host, config.port, config.collection_name) == ("chroma", 8000, "leaflets")
        assert config.persist_directory == Path("/srv/vectors")

    @pytest.mark.requirement("configuration", "Legacy directory setting")
    def test_legacy_directory(self, monkeypatch):
        monkeypatch.setenv("PERSIST_DIRECTORY", "/srv/legacy")
        assert VectorStoreConfig().persist_directory == Path("/srv/legacy")

        monkeypatch.setenv("CHROMA_PERSIST_DIR", "/srv/current")

        assert VectorStoreConfig().persist_directory == Path("/srv/current")

    @pytest.mark.requirement("configuration", "Invalid port")
    def test_invalid_port(self, monkeypatch):
        monkeypatch.setenv("CHROMA_PORT", "eight")

        with pytest.raises(ValueError, match="eight"):
            VectorStoreConfig()


@pytest.mark.requirement("configuration", "Selected model")
def test_selected_embedding_model(monkeypatch):
    monkeypatch.setenv("CHROMA_COLLECTION", "documents")
    monkeypatch.setenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")

    assert {get_param_set(name).embedding.model_name for name in PARAMETER_SETS} == {"BAAI/bge-small-en-v1.5"}
    assert VectorStoreConfig().collection_name == "documents.BAAI-bge-small-en-v1-5"
    assert PARAMETER_SETS["fast"].embedding.model_name == "sentence-transformers/all-MiniLM-L6-v2"


@pytest.mark.requirement("configuration", "No selection")
def test_no_embedding_model_selected(monkeypatch):
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    monkeypatch.setenv("CHROMA_COLLECTION", "documents")

    default_model = PARAMETER_SETS["fast"].embedding.model_name
    assert {get_param_set(name).embedding.model_name for name in PARAMETER_SETS} == {default_model}
    assert VectorStoreConfig().collection_name == "documents"


@pytest.mark.requirement("configuration", "A document is found with any parameter set")
def test_every_set_embeds_with_the_same_model(monkeypatch):
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    models = {name: s["embedding"]["model_name"] for name, s in available_param_sets().items()}
    assert len(set(models.values())) == 1, models
    # The rest of each set is untouched: only the model is shared.
    assert get_param_set("precise").retrieval == PARAMETER_SETS["precise"].retrieval
