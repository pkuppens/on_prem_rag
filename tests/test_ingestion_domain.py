"""Tests for the Ingestion Bounded Context domain layer.

Covers value objects.
"""

from __future__ import annotations

from backend.ingestion.domain.value_objects import (
    Chunk,
    ChunkMetadata,
    FileContentHash,
    IngestionDocument,
    IngestionResult,
)


class TestIngestionDocument:
    def test_from_text(self):
        doc = IngestionDocument.from_text("hello world", source="test.txt")
        assert doc.text == "hello world"
        assert doc.metadata["source"] == "test.txt"

    def test_content_property(self):
        doc = IngestionDocument(text="hello")
        assert doc.content == "hello"
        doc.content = "world"
        assert doc.text == "world"

    def test_default_metadata_is_empty(self):
        doc = IngestionDocument(text="hello")
        assert doc.metadata == {}


class TestChunk:
    def test_from_text(self):
        chunk = Chunk.from_text("hello", source="doc.txt")
        assert chunk.text == "hello"
        assert chunk.metadata["source"] == "doc.txt"

    def test_defaults(self):
        chunk = Chunk(text="hello")
        assert chunk.chunk_index == 0
        assert chunk.is_empty is False


class TestChunkMetadata:
    def test_creation(self):
        m = ChunkMetadata(chunk_index=0, document_id="doc1", document_name="test.pdf")
        assert m.chunk_index == 0
        assert m.document_id == "doc1"
        assert m.source == ""


class TestFileContentHash:
    def test_from_string(self):
        h = FileContentHash("hello")
        assert isinstance(h.value, str)
        assert len(h.value) == 64

    def test_from_bytes(self):
        h1 = FileContentHash(b"hello")
        h2 = FileContentHash("hello")
        assert h1 == h2

    def test_str_representation(self):
        h = FileContentHash("hello")
        assert str(h) == h.value

    def test_eq_string(self):
        h = FileContentHash("hello")
        assert h == h.value

    def test_eq_other_type(self):
        h = FileContentHash("hello")
        assert (h == 42) is False

    def test_hashable(self):
        h = FileContentHash("hello")
        assert hash(h) == hash(h.value)


class TestIngestionResult:
    def test_default_success(self):
        r = IngestionResult()
        assert r.success is True
        assert r.chunks_processed == 0

    def test_duplicate(self):
        r = IngestionResult(file_name="dup.pdf", was_duplicate=True)
        assert r.was_duplicate is True
        assert r.file_name == "dup.pdf"

    def test_failure(self):
        r = IngestionResult(success=False, error="something broke", file_name="bad.pdf")
        assert not r.success
        assert r.error == "something broke"
