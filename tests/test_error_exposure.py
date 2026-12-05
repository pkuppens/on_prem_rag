"""Server errors of the query service do not carry exception text to the caller."""

import asyncio
import io
from itertools import count
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient

from backend.ingestion.application import file_upload_service
from backend.query_service.api import documents
from backend.query_service.api.app import app

SECRET = "C:/srv/private/index.sqlite3: password=hunter2"
_hosts = count()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    return TestClient(app, client=(f"error-exposure-{next(_hosts)}", 50000))


def test_exception_text_stays_on_the_server(client, caplog):
    """As an administrator I want failures without internals in responses, so callers learn nothing about the server."""
    with patch("backend.query_service.api.query.query_service.query", side_effect=RuntimeError(SECRET)):
        response = client.post("/api/v1/retrieval/chunks", json={"query": "x"})

    assert response.status_code == 500
    assert "hunter2" not in response.text and "private" not in response.text
    assert "hunter2" in caplog.text


def test_development_environment_keeps_the_detail(client, monkeypatch):
    """As a developer I want to see the failure locally, so I can fix it without reading the log."""
    monkeypatch.setenv("ENVIRONMENT", "development")

    with patch("backend.query_service.api.query.query_service.query", side_effect=RuntimeError(SECRET)):
        assert "hunter2" in client.post("/api/v1/retrieval/chunks", json={"query": "x"}).json()["detail"]


@pytest.mark.parametrize("failure", [PermissionError(SECRET), OSError(SECRET), RuntimeError(SECRET)])
def test_failed_upload(client, failure):
    """As an administrator I want a failed upload to report no internals, neither in the response nor as progress."""
    with (
        patch("backend.query_service.api.documents.vector_store_manager.has_document_with_file_hash", side_effect=failure),
        patch("backend.query_service.api.documents.progress_notifier.notify", new_callable=AsyncMock) as notify,
    ):
        response = client.post("/api/v1/documents", files={"file": ("a.txt", b"text", "text/plain")})

    assert response.status_code == 500 and "hunter2" not in response.text
    assert notify.call_args.args[0].message == "Upload failed"


@pytest.mark.parametrize("broken", ["_validate_file", "UploadResponse"])
def test_failed_multi_file_upload(client, tmp_path, broken):
    """As an administrator I want a failed multi file upload to report no internals."""
    service = file_upload_service.FileUploadService(upload_dir=tmp_path)
    target = (service, broken) if broken == "_validate_file" else (file_upload_service, broken)
    upload = UploadFile(io.BytesIO(b"text"), filename="a.txt", size=4)

    with patch.object(*target, side_effect=RuntimeError(SECRET)):
        if broken == "_validate_file":
            assert "hunter2" not in str(asyncio.run(service.upload_multiple_files([upload], task_id="t")).rejected_files)
        else:
            with pytest.raises(HTTPException):
                asyncio.run(service.upload_multiple_files([upload], task_id="t"))
            assert service.get_processing_status("t").message == "Upload failed"


def test_failed_background_processing(client, tmp_path):
    """As a user I want a failed processing task to say so without internals."""
    with (
        patch.object(documents.file_upload_service, "update_processing_status") as update,
        patch.object(documents.document_processing_service, "process_documents", side_effect=RuntimeError(SECRET)),
    ):
        asyncio.run(documents.process_async_task_documents("no-such-task", "fast"))

    assert update.call_args.args[1:] == ("error", -1.0, "Processing failed")
