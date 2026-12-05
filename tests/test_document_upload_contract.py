"""Contract tests for document upload at ``POST /api/v1/documents``.

Scenarios of openspec/specs/document-ingestion/spec.md (SR-001, SR-004). The app, validation and file storage are real, in
a temporary upload folder; the vector store and the document processing are faked.
"""

from __future__ import annotations

import itertools
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.ingestion.application.file_upload_service import FileUploadService
from backend.query_service.api import documents
from backend.query_service.api.app import app
from backend.rag_pipeline.config.parameter_sets import DEFAULT_PARAM_SET_NAME, get_param_set

URL = "/api/v1/documents"
TEXT = "text/plain"
UNSAFE_NAMES = ["../escape.txt", "..\\escape.txt", "sub/escape.txt", "/etc/escape.txt", "..", "a..b/../c.txt"]
_hosts = itertools.count()


@pytest.fixture
def service(tmp_path: Path):
    """The documents routes with an upload folder in ``tmp_path`` and fake vector store and processing."""
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    store = MagicMock()
    store.has_document_with_file_hash.return_value = False
    processing = MagicMock()
    processing.process_document_background = AsyncMock()
    processing.process_documents = AsyncMock(return_value={"failed_files": 0, "processed_files": 1})
    with (
        patch.object(documents, "uploaded_files_dir", upload_dir),
        patch.object(documents, "file_upload_service", FileUploadService(upload_dir=upload_dir)),
        patch.object(documents, "vector_store_manager", store),
        patch.object(documents, "document_processing_service", processing),
    ):
        client = TestClient(app, client=(f"upload-contract-{next(_hosts)}", 50000))
        yield SimpleNamespace(client=client, root=tmp_path, upload_dir=upload_dir, store=store, processing=processing)


def written(service) -> list[str]:
    """Every file below the temporary root, so writes outside the upload folder show up too."""
    return sorted(path.relative_to(service.root).as_posix() for path in service.root.rglob("*") if path.is_file())


def upload(service, name: str = "note.txt", content: bytes = b"dose: one tablet", content_type: str = TEXT, **params):
    return service.client.post(URL, files={"file": (name, content, content_type)}, params=params)


def upload_many(service, *files: tuple[str, bytes, str]):
    return service.client.post(URL, params={"async": "true"}, files=[("files", file) for file in files])


class TestSingleFileUpload:
    @pytest.mark.requirement("document-ingestion", "New document")
    def test_new_document_is_stored_and_processed(self, service):
        response = upload(service)

        assert response.status_code == 201
        assert response.json()["file_id"] == "note.txt"
        assert response.json()["created"] is True
        assert (service.upload_dir / "note.txt").read_bytes() == b"dose: one tablet"
        service.processing.process_document_background.assert_awaited_once()
        assert service.processing.process_document_background.await_args.args[1] == "note.txt"

    @pytest.mark.requirement("document-ingestion", "Content already indexed")
    def test_indexed_content_is_not_processed_again(self, service):
        service.store.has_document_with_file_hash.return_value = True

        response = upload(service)

        assert response.status_code == 200
        assert response.json()["created"] is False
        assert written(service) == []
        service.processing.process_document_background.assert_not_awaited()

    @pytest.mark.requirement("document-ingestion", "Rejected upload")
    @pytest.mark.parametrize(
        "request_",
        [
            {"content": b""},
            {"name": "run.exe", "content_type": "application/octet-stream"},
        ],
        ids=["empty", "unsupported-type"],
    )
    def test_invalid_upload(self, service, request_):
        response = upload(service, **request_)

        assert response.status_code in (400, 422)
        assert response.headers["content-type"] == "application/problem+json"
        assert written(service) == []

    @pytest.mark.requirement("document-ingestion", "Rejected upload")
    def test_missing_file_field(self, service):
        response = service.client.post(URL, files={"other": ("note.txt", b"x", TEXT)})

        assert response.status_code == 400

    @pytest.mark.requirement("document-ingestion", "Unknown parameter set")
    def test_unknown_parameter_set_uses_the_default(self, service):
        response = upload(service, params_name="unknown-set")

        assert response.status_code == 201
        used = service.store.has_document_with_file_hash.call_args.kwargs["embedding_model"]
        assert used == get_param_set(DEFAULT_PARAM_SET_NAME).embedding.model_name


class TestMultiFileUpload:
    @pytest.mark.requirement("document-ingestion", "Valid and invalid files together")
    def test_each_file_is_accepted_or_rejected_with_a_reason(self, service):
        response = upload_many(service, ("good.txt", b"text", TEXT), ("empty.txt", b"", TEXT))

        body = response.json()
        assert response.status_code == 200
        assert body["accepted_files"] == ["good.txt"]
        assert [(r["filename"], r["error"]) for r in body["rejected_files"]] == [("empty.txt", "File cannot be empty")]
        assert len(written(service)) == 1
        assert written(service)[0].startswith(f"uploads/{body['task_id']}/good_")
        service.processing.process_documents.assert_awaited_once()

    @pytest.mark.requirement("document-ingestion", "Task status")
    def test_task_status(self, service):
        task_id = upload_many(service, ("good.txt", b"text", TEXT)).json()["task_id"]

        assert service.client.get(f"{URL}/tasks/{task_id}").json()["status"] == "completed"
        assert service.client.get(f"{URL}/tasks/unknown").status_code == 404

    @pytest.mark.requirement("document-ingestion", "Too many files")
    def test_more_than_ten_files(self, service):
        response = upload_many(service, *[(f"{i}.txt", b"text", TEXT) for i in range(11)])

        assert response.status_code == 400
        assert written(service) == []

    @pytest.mark.requirement("document-ingestion", "Too many files")
    def test_no_files_field(self, service):
        response = service.client.post(URL, params={"async": "true"}, files={"file": ("note.txt", b"x", TEXT)})

        assert response.status_code == 400


class TestUploadBounds:
    @pytest.mark.requirement("document-ingestion", "Unsafe file name")
    @pytest.mark.parametrize("name", UNSAFE_NAMES)
    def test_single_upload_cannot_leave_the_upload_folder(self, service, name):
        response = upload(service, name=name)

        assert response.status_code == 400
        assert written(service) == []

    @pytest.mark.requirement("document-ingestion", "Unsafe file name")
    @pytest.mark.parametrize("name", ["../escape.txt", "sub/escape.txt"])
    def test_multi_upload_cannot_leave_the_upload_folder(self, service, name):
        response = upload_many(service, (name, b"text", TEXT))

        assert response.json()["accepted_count"] == 0
        assert written(service) == []

    @pytest.mark.requirement("document-ingestion", "File too large")
    def test_oversized_file(self, service, monkeypatch):
        monkeypatch.setattr(FileUploadService, "MAX_FILE_SIZE", 10)

        single = upload(service, content=b"x" * 11)
        several = upload_many(service, ("big.txt", b"x" * 11, TEXT))

        assert single.status_code == 400
        assert several.json()["accepted_count"] == 0
        assert written(service) == []
