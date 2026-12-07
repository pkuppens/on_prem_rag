"""Document loader of the ingestion context.

As a developer I want every supported format, the duplicate rule and the error paths of the loader tested, so I can
trust what ends up in the vector store.
"""

from unittest.mock import patch

import pytest

pytest.importorskip("llama_index")

from backend.ingestion.infrastructure import document_loader as loader_module  # noqa: E402
from backend.ingestion.infrastructure.document_loader import DocumentLoader  # noqa: E402


@pytest.fixture
def loader() -> DocumentLoader:
    return DocumentLoader()


@pytest.fixture
def html_file(tmp_path):
    path = tmp_path / "page.html"
    path.write_text("<html><body><h1>Sleep</h1><p>Eight hours.</p><h2>Diet</h2><p>Fibre.</p></body></html>", encoding="utf-8")
    return path


@pytest.fixture
def md_file(tmp_path):
    path = tmp_path / "notes.md"
    path.write_text("# Sleep\n\nEight hours.\n\n## Diet\n\nFibre.\n", encoding="utf-8")
    return path


def test_html_text_and_headings_are_extracted(loader, html_file):
    documents, metadata = loader.load_document(html_file)

    assert "Eight hours." in documents[0].text and "<h1>" not in documents[0].text
    assert metadata["section_headings"] == ["Sleep", "Diet"]
    assert metadata["file_type"] == ".html" and metadata["file_hash"] and metadata["creation_date"]


def test_html_without_text_gets_a_placeholder(loader, tmp_path):
    path = tmp_path / "empty.htm"
    path.write_text("<html><body></body></html>", encoding="utf-8")

    documents, _ = loader.load_document(path)

    assert documents[0].text == "(No text content extracted from HTML)"


def test_markdown_headings_are_listed(loader, md_file):
    documents, metadata = loader.load_document(md_file)

    assert documents and metadata["section_headings"] == ["Sleep", "Diet"]


def test_plain_text_is_loaded(loader, tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("one line\nanother line\n", encoding="utf-8")

    documents, metadata = loader.load_document(path)

    assert "another line" in documents[0].text
    assert "section_headings" not in metadata


def test_same_file_is_skipped_per_parameter_key_only(loader, md_file):
    """The second embedding model must still index a file the first model already indexed."""
    assert loader.load_document(md_file, params_key="model-a")[0]
    assert loader.load_document(md_file, params_key="model-a")[0] == []
    assert loader.load_document(md_file, params_key="model-b")[0]


@pytest.mark.parametrize("name", ["missing.txt", "image.png"])
def test_unreadable_or_unsupported_files_are_refused(loader, tmp_path, name):
    path = tmp_path / name
    if name != "missing.txt":
        path.write_bytes(b"x")

    with pytest.raises(ValueError, match="not found|Unsupported"):
        loader.load_document(path)


def test_too_large_file_is_refused(loader, md_file):
    with patch.object(loader_module, "MAX_FILE_SIZE", 1), pytest.raises(ValueError, match="too large"):
        loader.load_document(md_file)


def test_processor_failure_becomes_os_error(loader, md_file):
    with patch.object(loader.processors[".md"], "load", side_effect=RuntimeError("boom")):
        with pytest.raises(OSError, match="boom"):
            loader.load_document(md_file)


def test_creation_date_falls_back_to_none_when_file_vanishes(loader, tmp_path):
    assert loader._extract_creation_date(tmp_path / "gone.txt") is None


def test_pdf_creation_date_is_read_from_metadata(loader, tmp_path):
    path = tmp_path / "a.pdf"
    path.write_bytes(b"%PDF")

    class Reader:
        metadata = {"/CreationDate": "D:20240131120000"}

        def __init__(self, _):
            pass

    with patch("pypdf.PdfReader", Reader):
        assert loader._extract_creation_date(path) == "2024-01-31"
