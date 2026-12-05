"""Component tests for the life of a document, from upload to deletion.

Scenarios of openspec/specs/document-ingestion/spec.md (SR-001, SR-005). The app, loading, chunking, the embedded vector
store and retrieval are real; embeddings count a few known words, so no model is loaded.
"""

from __future__ import annotations

import itertools
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.ingestion.application.file_upload_service import FileUploadService
from backend.ingestion.application.ingest_service import IngestionService
from backend.ingestion.domain.value_objects import IngestionDocument
from backend.ingestion.infrastructure.progress import progress_notifier
from backend.ingestion.infrastructure.vector_store import get_vector_store_write
from backend.query_service.api import documents
from backend.query_service.api.app import app
from backend.retrieval.application.search_service import create_retrieval_service
from backend.retrieval.infrastructure.vector_store_config import VectorStoreConfig

URL = "/api/v1/documents"
DOSING = b"Ibuprofen dosing: take one ibuprofen tablet of 400 mg with food."
SLEEP = b"Sleep hygiene: keep a regular sleep schedule and a dark bedroom."
_hosts = itertools.count()


class WordCountEmbedder:
    def __init__(self) -> None:
        self.error: Exception | None = None

    def get_text_embedding(self, text: str) -> list[float]:
        if self.error:
            raise self.error
        words = text.lower().replace(":", " ").split()
        return [float(words.count(word)) for word in ("ibuprofen", "sleep")] + [0.1]

    def get_text_embedding_batch(self, texts: list[str], **kwargs) -> list[list[float]]:
        return [self.get_text_embedding(text) for text in texts]


@pytest.fixture
def library(tmp_path):
    """The document routes over an empty upload folder and an empty embedded vector store."""
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    config = VectorStoreConfig(host=None, persist_directory=tmp_path / "vectors", collection_name="library")
    store = get_vector_store_write(config)
    embedder = WordCountEmbedder()
    ingestion = IngestionService(embedding_provider=embedder, vector_store=store)
    notify = AsyncMock()
    with (
        patch.object(documents, "uploaded_files_dir", uploads),
        patch.object(documents, "vector_store_manager", store),
        patch.object(documents, "file_upload_service", FileUploadService(upload_dir=uploads)),
        patch.object(documents.document_processing_service, "_inner", ingestion),
        patch.object(progress_notifier, "notify", notify),
    ):
        client = TestClient(app, client=(f"lifecycle-{next(_hosts)}", 50000))

        def search(question: str) -> list[dict]:
            """Search the way the query side does: a new reader of the same store configuration."""
            reader = create_retrieval_service(
                persist_dir=str(config.persist_directory), collection_name=config.collection_name, embedding_provider=embedder
            )
            return reader.retrieve(question, top_k=10)

        def upload(name: str, content: bytes, content_type: str = "text/plain"):
            return client.post(URL, files={"file": (name, content, content_type)})

        def progress() -> list[tuple[str, int]]:
            return [(call.args[0].file_id, call.args[0].progress) for call in notify.await_args_list]

        yield SimpleNamespace(
            client=client, config=config, embedder=embedder, uploads=uploads, search=search, upload=upload, progress=progress
        )


class TestProcessing:
    @pytest.mark.requirement("document-ingestion", "Processed document is searchable")
    def test_upload_becomes_searchable(self, library):
        assert library.upload("dosing.txt", DOSING).status_code == 201
        assert library.upload("sleep.txt", SLEEP).status_code == 201

        best = library.search("ibuprofen")[0]

        assert (best["document_name"], best["page_number"]) == ("dosing.txt", 1)
        assert "400 mg" in best["text"]
        assert library.progress()[-1] == ("sleep.txt", 100)

    @pytest.mark.requirement("document-ingestion", "Pages without text")
    def test_blank_pages_do_not_shift_embeddings(self, tmp_path):
        pages = ["Ibuprofen dosing with ibuprofen.", "", "Sleep schedule for better sleep."]
        loader = MagicMock()
        loader.load_document.return_value = ([IngestionDocument(text=text) for text in pages], {})
        config = VectorStoreConfig(host=None, persist_directory=tmp_path, collection_name="pages")
        embedder = WordCountEmbedder()
        service = IngestionService(document_loader=loader, embedding_provider=embedder, vector_store=get_vector_store_write(config))
        source = tmp_path / "manual.pdf"
        source.write_bytes(b"%PDF")

        result = service.process_document_sync(source, deduplicate=False)

        reader = create_retrieval_service(persist_dir=str(tmp_path), collection_name="pages", embedding_provider=embedder)
        found = reader.retrieve("sleep", top_k=10)
        assert result.records_stored == 2
        assert (found[0]["page_number"], found[0]["similarity_score"] > 0.9) == (3, True)
        assert "Sleep schedule" in found[0]["text"]

    @pytest.mark.requirement("document-ingestion", "Same name, different type")
    def test_same_stem_does_not_overwrite(self, library):
        library.upload("report.md", DOSING, "text/markdown")

        library.upload("report.txt", SLEEP)

        assert {r["document_name"] for r in library.search("sleep")} == {"report.md", "report.txt"}

    @pytest.mark.requirement("document-ingestion", "New version of a document")
    def test_new_version_replaces_the_old_chunks(self, library):
        library.upload("guide.txt", DOSING)

        library.upload("guide.txt", SLEEP)

        texts = [r["text"] for r in library.search("sleep")]
        assert len(texts) == 1 and "Sleep hygiene" in texts[0]

    @pytest.mark.requirement("document-ingestion", "Duplicate is not indexed twice")
    def test_duplicate(self, library):
        library.upload("dosing.txt", DOSING)

        response = library.upload("copy.txt", DOSING)

        assert (response.status_code, response.json()["created"]) == (200, False)
        assert [r["document_name"] for r in library.search("ibuprofen")] == ["dosing.txt"]

    @pytest.mark.requirement("document-ingestion", "Index survives a restart")
    def test_persistence(self, library):
        library.upload("dosing.txt", DOSING)

        reopened = get_vector_store_write(library.config)

        assert reopened.delete_by_document_name("dosing.txt") == 1

    @pytest.mark.requirement("document-ingestion", "Processing fails")
    @pytest.mark.parametrize("broken", ["embedding", "file"])
    def test_failure_is_reported_as_progress(self, library, broken):
        if broken == "embedding":
            library.embedder.error = RuntimeError("embedding model offline")
            library.upload("dosing.txt", DOSING)
        else:
            library.upload("broken.pdf", b"not a pdf", "application/pdf")

        assert library.progress()[-1][1] == -1
        library.embedder.error = None
        assert library.search("ibuprofen") == []


class TestListAndFetch:
    @pytest.mark.requirement("document-ingestion", "Listed documents")
    def test_both_upload_forms_are_listed_and_fetchable(self, library):
        library.upload("single.txt", DOSING)
        library.client.post(f"{URL}?async=true", files=[("files", ("batch.txt", SLEEP, "text/plain"))])

        names = library.client.get(URL).json()["files"]

        assert len(names) == 2 and "single.txt" in names
        batch = next(name for name in names if name.startswith("batch_"))
        assert library.client.get(f"{URL}/{batch}/content").content == SLEEP
        assert {r["document_name"] for r in library.search("sleep")} == set(names)

    @pytest.mark.requirement("document-ingestion", "Fetch content")
    def test_fetch_bytes_and_text(self, library):
        library.upload("dosing.txt", DOSING)

        assert library.client.get(f"{URL}/dosing.txt/content").content == DOSING
        text = library.client.get(f"{URL}/dosing.txt/content?format=text")
        assert text.headers["content-type"].startswith("text/plain")
        assert text.content == DOSING

    @pytest.mark.requirement("document-ingestion", "No plain text")
    def test_text_of_an_unsupported_type(self, library):
        (library.uploads / "scan.pdf").write_bytes(b"%PDF")

        assert library.client.get(f"{URL}/scan.pdf/content?format=text").status_code == 400
        assert library.client.get(f"{URL}/scan.pdf/content").headers["content-type"] == "application/pdf"

    @pytest.mark.requirement("document-ingestion", "Unknown or unsafe document")
    @pytest.mark.parametrize(("name", "status"), [("missing.txt", 404), ("..secret", 400)])
    def test_unknown_or_unsafe_name(self, library, name, status):
        assert library.client.get(f"{URL}/{name}/content").status_code == status
        assert library.client.delete(f"{URL}/{name}").status_code == status


class TestDeletion:
    @pytest.mark.requirement("document-ingestion", "Deleted document is gone")
    def test_delete(self, library):
        library.upload("dosing.txt", DOSING)
        library.upload("sleep.txt", SLEEP)

        assert library.client.delete(f"{URL}/dosing.txt").status_code == 204

        assert library.client.get(URL).json() == {"files": ["sleep.txt"]}
        assert [r["document_name"] for r in library.search("ibuprofen")] == ["sleep.txt"]
        assert library.client.delete(f"{URL}/dosing.txt").status_code == 404
