"""Component tests for retrieval over an embedded vector store.

Scenarios of openspec/specs/retrieval/spec.md (SR-003). The store, BM25 index, fusion and re-ranking are real. Embeddings
count a few known words, so similarity is predictable, and the cross-encoder model is faked.
"""

from __future__ import annotations

import itertools
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.ingestion.domain.value_objects import Chunk
from backend.ingestion.infrastructure.vector_store import get_vector_store_write
from backend.query_service.api import query
from backend.query_service.api.app import app
from backend.retrieval.application.search_service import create_retrieval_service
from backend.retrieval.infrastructure.vector_store_config import VectorStoreConfig

VOCABULARY = ["pain", "sleep", "diet", "ibuprofen"]
STRATEGIES = ["dense", "sparse", "bm25", "hybrid"]
_hosts = itertools.count()

CORPUS = {
    "painkillers.pdf": "ibuprofen relieves pain pain",
    "copy.pdf": "ibuprofen relieves pain pain",
    "sleep.pdf": "sleep hygiene improves sleep and eases pain",
    "diet.pdf": "a diet for the patiënt",
    "codes.pdf": "code J45 means asthma",
}


class WordCountEmbedder:
    def get_text_embedding(self, text: str) -> list[float]:
        words = text.lower().split()
        return [float(words.count(word)) for word in VOCABULARY] + [0.1]


@pytest.fixture(scope="module")
def config(tmp_path_factory) -> VectorStoreConfig:
    config = VectorStoreConfig(host=None, persist_directory=tmp_path_factory.mktemp("retrieval"), collection_name="corpus")
    chunks = [
        Chunk(text=text, chunk_index=0, document_name=name, document_id=f"{name}_0", page_number=3) for name, text in CORPUS.items()
    ]
    get_vector_store_write(config).store_chunks(chunks, [WordCountEmbedder().get_text_embedding(c.text) for c in chunks])
    return config


def service(config: VectorStoreConfig, strategy: str = "dense", **options):
    return create_retrieval_service(
        strategy=strategy,
        persist_dir=str(config.persist_directory),
        collection_name=config.collection_name,
        embedding_provider=WordCountEmbedder(),
        **options,
    )


def names(results) -> list[str]:
    return [r["document_name"] for r in results]


class TestSources:
    @pytest.mark.requirement("retrieval", "Source reference")
    @pytest.mark.parametrize("strategy", STRATEGIES)
    def test_results_name_document_and_page(self, config, strategy):
        results = service(config, strategy).retrieve("ibuprofen pain", top_k=3)

        assert results
        for result in results:
            assert result["text"] == CORPUS[result["document_name"]]
            assert (result["page_number"], result["record_id"]) == (3, f"{result['document_name']}_0")
        scores = [r["similarity_score"] for r in results]
        assert scores == sorted(scores, reverse=True)

    @pytest.mark.requirement("retrieval", "Empty store")
    @pytest.mark.parametrize("strategy", STRATEGIES)
    def test_empty_store(self, tmp_path, strategy):
        empty = VectorStoreConfig(host=None, persist_directory=tmp_path, collection_name="nothing")

        assert service(empty, strategy).retrieve("pain") == []


class TestDense:
    @pytest.mark.requirement("retrieval", "Dense ranking")
    def test_ranked_by_embedding_similarity(self, config):
        results = service(config).retrieve("sleep", top_k=5)

        assert results[0]["document_name"] == "sleep.pdf"
        assert results[0]["similarity_score"] > results[1]["similarity_score"]

    @pytest.mark.requirement("retrieval", "Unknown strategy")
    def test_unknown_strategy_is_dense(self, config):
        assert service(config, "magic").retrieve("sleep") == service(config).retrieve("sleep")


class TestSparse:
    @pytest.mark.requirement("retrieval", "Exact term")
    @pytest.mark.parametrize("strategy", ["sparse", "bm25"])
    def test_exact_term(self, config, strategy):
        results = service(config, strategy).retrieve("J45 sleep")

        assert set(names(results)) == {"codes.pdf", "sleep.pdf"}
        assert results[0]["similarity_score"] == 1.0
        assert 0 < results[1]["similarity_score"] <= 1.0

    @pytest.mark.requirement("retrieval", "Only match")
    def test_single_match_passes_the_threshold(self, config):
        results = service(config, "sparse").retrieve("J45", similarity_threshold=0.7)

        assert names(results) == ["codes.pdf"]

    @pytest.mark.requirement("retrieval", "Only match")
    def test_single_chunk_store(self, tmp_path):
        alone = VectorStoreConfig(host=None, persist_directory=tmp_path, collection_name="alone")
        get_vector_store_write(alone).store_chunks([Chunk(text="asthma", document_name="a.pdf", document_id="a_0")], [[1.0]])

        results = service(alone, "sparse").retrieve("asthma", similarity_threshold=0.7)

        assert names(results) == ["a.pdf"]

    @pytest.mark.requirement("retrieval", "Accented words")
    def test_accented_word(self, config):
        assert names(service(config, "sparse").retrieve("patiënt")) == ["diet.pdf"]
        assert service(config, "sparse").retrieve("nt") == []


class TestHybrid:
    @pytest.mark.requirement("retrieval", "Hybrid ranking")
    def test_found_by_both_comes_first(self, config):
        # Dense finds every chunk; only the sleep chunk and the code chunk share a word with the query.
        results = service(config, "hybrid").retrieve("asthma", top_k=5)

        assert results[0]["document_name"] == "codes.pdf"
        assert results[0]["similarity_score"] == 1.0
        assert len(results) == 5


class FakeCrossEncoder:
    scores: dict[str, float] = {}
    seen: list[int] = []

    def __init__(self, model_name: str) -> None:
        pass

    def predict(self, pairs):
        FakeCrossEncoder.seen.append(len(pairs))
        return [self.scores.get(text, 0.0) for _, text in pairs]


@pytest.fixture
def cross_encoder():
    FakeCrossEncoder.scores, FakeCrossEncoder.seen = {}, []
    with patch("sentence_transformers.CrossEncoder", FakeCrossEncoder):
        yield FakeCrossEncoder


class TestReranking:
    @pytest.mark.requirement("retrieval", "Cross-encoder")
    def test_cross_encoder_decides_the_order(self, config, cross_encoder):
        cross_encoder.scores = {CORPUS["diet.pdf"]: 9.0, CORPUS["sleep.pdf"]: 5.0}

        results = service(config, use_reranker=True).retrieve("ibuprofen pain", top_k=2)

        assert names(results) == ["diet.pdf", "sleep.pdf"]
        assert results[0]["similarity_score"] == 1.0
        assert cross_encoder.seen == [len(CORPUS)]

    @pytest.mark.requirement("retrieval", "Equally relevant candidates")
    @pytest.mark.parametrize(("strategy", "query", "count"), [("dense", "pain", 3), ("sparse", "J45", 1)])
    def test_ties_keep_the_full_score(self, config, cross_encoder, strategy, query, count):
        results = service(config, strategy, use_reranker=True).retrieve(query, top_k=3, similarity_threshold=0.7)

        assert [r["similarity_score"] for r in results] == [1.0] * count

    @pytest.mark.requirement("retrieval", "Diversity")
    def test_repetition_is_passed_over(self, config):
        plain = service(config).retrieve("ibuprofen pain pain", top_k=2)
        diverse = service(config, use_mmr=True, mmr_lambda=0.3).retrieve("ibuprofen pain pain", top_k=2)

        assert set(names(plain)) == {"painkillers.pdf", "copy.pdf"}
        assert len(diverse) == 2
        assert len({"painkillers.pdf", "copy.pdf"} & set(names(diverse))) == 1


class TestLimits:
    @pytest.mark.requirement("retrieval", "Limit and threshold")
    def test_limit_and_threshold(self, config):
        assert len(service(config).retrieve("pain", top_k=2)) == 2

        results = service(config).retrieve("sleep", top_k=5, similarity_threshold=0.8)

        assert names(results) == ["sleep.pdf"]
        assert all(r["similarity_score"] >= 0.8 for r in results)


class TestChunkSearchRoute:
    @pytest.fixture
    def client(self, config):
        with (
            patch.object(query.query_service.vector_store_manager, "config", config),
            patch("backend.rag_pipeline.services.query_service.collection_name_for", return_value=config.collection_name),
            patch("backend.rag_pipeline.core.embeddings.get_embedding_model", return_value=WordCountEmbedder()),
        ):
            yield TestClient(app, client=(f"chunk-search-{next(_hosts)}", 50000))

    @pytest.mark.requirement("retrieval", "Chunk search")
    def test_chunks_carry_their_own_score(self, client):
        response = client.post("/api/v1/retrieval/chunks", json={"query": "sleep", "top_k": 5})

        assert response.status_code == 200
        body = response.json()
        results = body["all_results"]
        assert results[0]["document_name"] == "sleep.pdf"
        assert body["primary_result"] == results[0]["text"] == CORPUS["sleep.pdf"]
        assert all(r["text"] == CORPUS[r["document_name"]] and r["page_number"] == 3 for r in results)
        scores = [r["similarity_score"] for r in results]
        assert scores == sorted(scores, reverse=True) and scores[0] > scores[1]
        assert len(client.post("/api/v1/retrieval/chunks", json={"query": "sleep", "top_k": 2}).json()["all_results"]) == 2

    @pytest.mark.requirement("retrieval", "Chunk search without a query")
    @pytest.mark.parametrize("payload", [{}, {"query": ""}])
    def test_no_query(self, client, payload):
        with patch.object(query.query_service, "query") as search:
            assert client.post("/api/v1/retrieval/chunks", json=payload).status_code in (400, 422)

        search.assert_not_called()
