"""Contract tests for configuration.

Scenarios of openspec/specs/configuration/spec.md (SR-006, SSR-VEC-003).
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.ingestion.application.ingest_service import IngestionService
from backend.ingestion.infrastructure.vector_store import get_vector_store_write
from backend.query_service.api.app import app
from backend.rag_pipeline.config.model_store import store_config_for
from backend.rag_pipeline.config.parameter_sets import (
    DEFAULT_PARAM_SET_NAME,
    PARAMETER_SETS,
    available_param_sets,
    get_param_set,
)
from backend.retrieval.infrastructure.vector_store import get_vector_store_read
from backend.retrieval.infrastructure.vector_store_config import EmbeddingModelMismatchError, VectorStoreConfig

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


def _models() -> dict[str, str]:
    return {name: get_param_set(name).embedding.model_name for name in PARAMETER_SETS}


@pytest.mark.requirement("configuration", "Selected model")
def test_selected_embedding_model(monkeypatch):
    monkeypatch.setenv("CHROMA_COLLECTION", "documents")
    monkeypatch.setenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")

    assert set(_models().values()) == {"BAAI/bge-small-en-v1.5"}
    assert store_config_for("BAAI/bge-small-en-v1.5").collection_name == "documents.BAAI-bge-small-en-v1-5"
    assert PARAMETER_SETS["fast"].embedding.model_name == "sentence-transformers/all-MiniLM-L6-v2"


@pytest.mark.requirement("configuration", "No selection")
def test_no_embedding_model_selected(monkeypatch):
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    monkeypatch.setenv("CHROMA_COLLECTION", "documents")

    assert all(get_param_set(name) is params for name, params in PARAMETER_SETS.items())
    assert len(set(_models().values())) > 1, "the sets are meant to differ in model, so models can be compared"
    assert VectorStoreConfig().collection_name == "documents"


@pytest.mark.requirement("configuration", "Every model has a collection of its own")
def test_every_model_has_its_own_collection(monkeypatch):
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    monkeypatch.setenv("CHROMA_COLLECTION", "documents")
    models = set(_models().values())

    names = {m: store_config_for(m).collection_name for m in models}

    assert len(set(names.values())) == len(models)
    # What was stored before models were separated is the default set's, and stays reachable.
    assert names[PARAMETER_SETS[DEFAULT_PARAM_SET_NAME].embedding.model_name] == "documents"


@pytest.mark.requirement("configuration", "A collection refuses another model")
def test_collection_refuses_another_model(tmp_path):
    first = VectorStoreConfig(persist_directory=tmp_path, collection_name="shared", embedding_model="model-a")
    get_vector_store_write(first)

    get_vector_store_write(first)  # the same model again is fine
    for open_store in (get_vector_store_write, get_vector_store_read):
        with pytest.raises(EmbeddingModelMismatchError, match="model-a.*model-b"):
            open_store(VectorStoreConfig(persist_directory=tmp_path, collection_name="shared", embedding_model="model-b"))


@pytest.mark.requirement("configuration", "Models are used side by side")
def test_two_models_side_by_side(monkeypatch, tmp_path):
    """Documents embedded with two models, of different vector sizes, end up apart and each is found by its own model."""
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "vectors"))
    monkeypatch.setenv("CHROMA_COLLECTION", "documents")
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    sizes = {"model-a": 3, "model-b": 5}

    class Embedder:
        def __init__(self, size: int) -> None:
            self.size = size

        def get_text_embedding(self, text: str) -> list[float]:
            return [1.0] * self.size

        def get_text_embedding_batch(self, texts: list[str], **kwargs) -> list[list[float]]:
            return [self.get_text_embedding(t) for t in texts]

    document = tmp_path / "note.txt"
    document.write_text("Ibuprofen is a painkiller that is taken with food to protect the stomach.")
    monkeypatch.setattr(
        "backend.rag_pipeline.utils.embedding_model_utils.get_embedding_model", lambda model, *a, **k: Embedder(sizes[model])
    )
    service = IngestionService()

    stored = {model: service.process_document_sync(document, embedding_model=model).records_stored for model in sizes}

    assert all(count > 0 for count in stored.values())
    # Read through the stores that wrote: a second Chroma client may not yet see what the first has not flushed.
    collections = {model: service.store_for(model)._collection for model in sizes}
    assert {model: c.count() for model, c in collections.items()} == stored
    assert len({c.name for c in collections.values()}) == len(sizes)
    for model, size in sizes.items():
        assert collections[model].query(query_embeddings=[[1.0] * size], n_results=1)["ids"][0], f"{model} finds its own document"
