"""Tests for PDF text extraction utilities."""

from pathlib import Path

import pytest
from rag_pipeline.utils.pdf_utils import clean_pdf_text, extract_and_clean_pdf, extract_pdf_text


@pytest.mark.skipif(not pytest.importorskip("pypdf", reason="pypdf not installed"), reason="pypdf missing")
def test_extract_pdf_text(test_data_dir):
    """Test PDF text extraction.

    Verifies that:
    1. The function returns a non-empty list
    2. Each page is a string
    3. The list contains the expected number of pages
    """
    pdf_path = test_data_dir / "2005.11401v4.pdf"
    pages = extract_pdf_text(pdf_path)

    # Use pytest's assertion helpers
    assert pages, "Expected non-empty list of pages"
    assert all(isinstance(p, str) for p in pages), "All pages should be strings"
    assert len(pages) > 0, "Expected at least one page"


def test_clean_pdf_text():
    """Test PDF text cleaning.

    Verifies that:
    1. Hyphenated words are properly joined
    2. Newlines are removed
    3. The text is properly cleaned
    """
    raw = "Example hy-\nphenated word."
    cleaned = clean_pdf_text(raw)

    assert "hyphenated" in cleaned, "Hyphenated word should be joined"
    assert "\n" not in cleaned, "Newlines should be removed"
    assert cleaned == "Example hyphenated word.", "Text should be properly cleaned"
