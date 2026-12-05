"""Component tests for the ingestion write adapter, with an embedded ChromaDB store in ``tmp_path`` (#299, SR-005).

Embeddings are small fixed vectors; no model is loaded.
"""

from __future__ import annotations

import pytest

from backend.ingestion.domain.value_objects import Chunk
from backend.ingestion.infrastructure.vector_store import ChromaVectorStoreWriteAdapter, get_vector_store_write
from backend.retrieval.infrastructure.vector_store_config import VectorStoreConfig


def chunk(document: str, index: int, text: str, **fields) -> Chunk:
    return Chunk(text=text, chunk_index=index, document_name=document, document_id=f"{document}_{index}", **fields)


@pytest.fixture
def config(tmp_path) -> VectorStoreConfig:
    return VectorStoreConfig(host=None, persist_directory=tmp_path / "chroma", collection_name="ingest-test")


@pytest.fixture
def store(config) -> ChromaVectorStoreWriteAdapter:
    return get_vector_store_write(config)


def stored(store: ChromaVectorStoreWriteAdapter) -> dict:
    return store._collection.get(include=["documents", "metadatas"])


def test_stored_chunks_keep_their_text_and_source_reference(store):
    count = store.store_chunks(
        [chunk("report.pdf", 0, "first", page_number=3, page_label="iii", source="/docs/report.pdf")],
        [[1.0, 0.0]],
        file_content_hash="hash-1",
        embedding_model="model-a",
    )

    assert count == 1
    result = stored(store)
    assert result["ids"] == ["report.pdf_0"]
    assert result["documents"] == ["first"]
    metadata = result["metadatas"][0]
    assert (metadata["document_name"], metadata["page_number"], metadata["page_label"]) == ("report.pdf", 3, "iii")
    assert (metadata["file_content_hash"], metadata["embedding_model"]) == ("hash-1", "model-a")


def test_chunk_without_page_or_id_is_stored_with_placeholders(store):
    store.store_chunks([Chunk(text="loose", document_name="note.txt")], [[1.0, 0.0]])

    result = stored(store)
    assert result["ids"] == ["chunk_0"]
    assert result["metadatas"][0]["page_number"] == "unknown"


def test_chunks_without_an_embedding_are_not_stored(store):
    chunks = [chunk("report.pdf", 0, "first"), chunk("report.pdf", 1, "second")]

    assert store.store_chunks(chunks, [[1.0, 0.0]]) == 1
    assert store.store_chunks(chunks, []) == 0
    assert stored(store)["documents"] == ["first"]


def test_embeddings_without_metadata_are_accepted(store):
    store.add_embeddings(["a"], [[1.0, 0.0]])

    assert stored(store)["ids"] == ["a"]


def test_delete_removes_only_the_chunks_of_that_document(store):
    store.store_chunks(
        [chunk("old.pdf", 0, "a"), chunk("old.pdf", 1, "b"), chunk("keep.pdf", 0, "c")],
        [[1.0, 0.0], [0.0, 1.0], [1.0, 1.0]],
    )

    assert store.delete_by_document_name("old.pdf") == 2
    assert store.delete_by_document_name("old.pdf") == 0
    assert stored(store)["ids"] == ["keep.pdf_0"]


def test_duplicate_detection_is_scoped_to_the_embedding_model(store):
    store.store_chunks([chunk("report.pdf", 0, "first")], [[1.0, 0.0]], file_content_hash="hash-1", embedding_model="model-a")

    assert store.has_document_with_file_hash("hash-1")
    assert store.has_document_with_file_hash("hash-1", embedding_model="model-a")
    assert not store.has_document_with_file_hash("hash-1", embedding_model="model-b")
    assert not store.has_document_with_file_hash("hash-2")


def test_stored_chunks_survive_reopening_the_store(config):
    get_vector_store_write(config).store_chunks([chunk("report.pdf", 0, "first")], [[1.0, 0.0]], file_content_hash="hash-1")

    assert get_vector_store_write(config).has_document_with_file_hash("hash-1")
