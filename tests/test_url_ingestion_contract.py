"""Contract tests: ingestion from a URL does not reach the server's own network.

Scenarios of openspec/specs/document-ingestion/spec.md (SR-001). The route and the fetching are real; name lookup and
the remote server are replaced.
"""

from itertools import count
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.query_service.api import documents
from backend.query_service.api.app import app

URL = "/api/v1/documents/ingest-from-url"
HOSTS = {
    "public.example": ["93.184.215.14"],
    "internal.example": ["10.1.2.3"],
    "mixed.example": ["93.184.215.14", "127.0.0.1"],
}
_clients = count()
_RealClient = httpx.AsyncClient


@pytest.fixture
def remote(tmp_path, monkeypatch):
    """A remote server answering from ``routes``; ``requests`` records what was actually asked for."""
    monkeypatch.delenv("INGEST_URL_ALLOWED_PRIVATE_HOSTS", raising=False)
    monkeypatch.setattr(documents, "uploaded_files_dir", tmp_path)
    requests: list[httpx.Request] = []
    routes: dict[str, httpx.Response] = {}

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return routes.get(request.url.path, httpx.Response(200, content=b"text"))

    with (
        patch("backend.ingestion.infrastructure.url_fetch.resolve_host", lambda host: HOSTS.get(host, [host])),
        patch.object(documents.httpx, "AsyncClient", lambda **kwargs: _RealClient(transport=httpx.MockTransport(answer), **kwargs)),
        patch.object(documents, "process_document_background"),
    ):
        client = TestClient(app, client=(f"url-ingestion-{next(_clients)}", 50000))

        def ingest(url: str) -> httpx.Response:
            return client.post(URL, json={"url": url})

        ingest.requests, ingest.routes, ingest.folder = requests, routes, tmp_path
        yield ingest


@pytest.mark.requirement("document-ingestion", "Internal address")
@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/a.txt",
        "http://169.254.169.254/latest/meta-data",
        "http://192.168.1.10/a.txt",
        "http://[::1]/a.txt",
        "http://[::ffff:127.0.0.1]/a.txt",
        "http://internal.example/a.txt",
        "http://mixed.example/a.txt",
    ],
)
def test_internal_address_is_not_requested(remote, url):
    response = remote(url)

    assert response.status_code == 400
    assert "non-public" in response.json()["detail"]
    assert remote.requests == [] and list(remote.folder.iterdir()) == []


@pytest.mark.requirement("document-ingestion", "Internal address")
def test_redirect_to_an_internal_address(remote):
    remote.routes["/a.txt"] = httpx.Response(302, headers={"location": "http://internal.example/secret.txt"})

    assert remote("http://public.example/a.txt").status_code == 400
    assert [r.url.path for r in remote.requests] == ["/a.txt"]


@pytest.mark.requirement("document-ingestion", "Internal address")
def test_endless_redirects(remote):
    remote.routes["/a.txt"] = httpx.Response(302, headers={"location": "/a.txt"})

    assert remote("http://public.example/a.txt").status_code == 400
    assert len(remote.requests) == 6


@pytest.mark.requirement("document-ingestion", "Allowed internal host")
def test_allowed_host(remote, monkeypatch):
    monkeypatch.setenv("INGEST_URL_ALLOWED_PRIVATE_HOSTS", "other.example, internal.example")

    assert remote("http://internal.example/a.txt").status_code == 200
    assert (remote.folder / "a.txt").read_bytes() == b"text"


@pytest.mark.requirement("document-ingestion", "Checked address")
def test_request_goes_to_the_checked_address(remote):
    remote.routes["/a.txt"] = httpx.Response(301, headers={"location": "/b.txt"})

    assert remote("https://public.example/a.txt").status_code == 200

    assert [(r.url.host, r.url.path) for r in remote.requests] == [("93.184.215.14", "/a.txt"), ("93.184.215.14", "/b.txt")]
    assert all(r.headers["host"] == "public.example" and r.extensions["sni_hostname"] == "public.example" for r in remote.requests)


def test_file_name_cannot_leave_the_upload_folder(remote):
    remote.routes["/a.txt"] = httpx.Response(200, headers={"content-disposition": 'attachment; filename=".."'}, content=b"text")

    assert remote("http://public.example/a.txt").json()["file_id"] == "document.txt"
