"""Validation of RAG parameter sets.

As a developer I want invalid parameters reported, so a bad parameter set never reaches the pipeline.
"""

from backend.rag_pipeline.config.parameter_sets import (
    PARAMETER_SETS,
    ChunkingParams,
    EmbeddingParams,
    LLMParams,
    RetrievalParams,
)


def test_every_named_set_is_valid():
    assert all(not params.validate() for params in PARAMETER_SETS.values())


def test_chunking_errors():
    assert ChunkingParams(chunk_size=0, chunk_overlap=0).validate() == ["chunk_size must be positive"]
    assert "chunk_overlap must be non-negative" in ChunkingParams(chunk_size=10, chunk_overlap=-1).validate()
    assert "chunk_overlap must be less than chunk_size" in ChunkingParams(chunk_size=10, chunk_overlap=10).validate()


def test_embedding_needs_a_model():
    assert EmbeddingParams(model_name="").validate() == ["model_name must be specified"]


def test_llm_errors():
    errors = LLMParams(model_name="", temperature=2, max_tokens=0).validate()
    assert len(errors) == 3


def test_retrieval_errors():
    errors = RetrievalParams(top_k=0, strategy="magic", hybrid_alpha=2, mmr_lambda=-1).validate()
    assert len(errors) == 4
