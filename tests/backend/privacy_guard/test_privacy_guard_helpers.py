"""Behaviour tests for privacy_guard helpers: prompt formatting, JSON parsing and PII value transforms.

As a privacy officer I want the helpers that prepare LLM prompts and generalise PII
(age, postal code) to behave predictably, so no exact identifier leaks into a cloud request.
"""

import pytest

from backend.privacy_guard.domain.value_objects import (
    CloudEligibility,
    PIICategory,
    PIIDetection,
    age_to_decade,
    postal_code_to_region,
)
from backend.privacy_guard.infrastructure.llm_prompts import format_pii_list, parse_json_response


@pytest.mark.parametrize(
    ("age", "expected"),
    [(38, "30s"), (45, "40s"), (69, "60s"), (70, "70+"), (72, "70+"), (95, "90+")],
    ids=["thirties", "forties", "just-below-70", "seventy", "seventy-two", "ninety-five"],
)
def test_age_to_decade_generalises_exact_age(age: int, expected: str) -> None:
    """An exact age becomes a decade, with ages from 70 shown as open-ended."""
    assert age_to_decade(age) == expected


@pytest.mark.parametrize(
    ("postal_code", "expected"),
    [("1234 AB", "12xx regio"), ("1234AB", "12xx regio"), ("AB", "[REGIO]"), ("5", "[REGIO]"), ("", "[REGIO]")],
    ids=["with-space", "compact", "no-digits", "single-digit", "empty"],
)
def test_postal_code_to_region_keeps_only_two_digits(postal_code: str, expected: str) -> None:
    """Only the first two digits survive; too little input gives a placeholder."""
    assert postal_code_to_region(postal_code) == expected


def test_dutch_label_is_defined_for_direct_identifiers() -> None:
    """Audit logs get a Dutch label for the BSN category."""
    assert PIICategory.BSN.dutch_label == "BSN"


def test_denied_pii_remains_names_the_categories_and_falls_back_to_local() -> None:
    """A denial for remaining PII lists the categories and routes the query to the local LLM."""
    result = CloudEligibility.denied_pii_remains({PIICategory.BSN})

    assert result.eligible is False
    assert result.fallback_to_local is True
    assert "BSN" in result.reason


def test_format_pii_list_empty_reports_no_pii() -> None:
    """No detections produce the Dutch 'nothing detected' sentence."""
    assert format_pii_list([]) == "Geen PII gedetecteerd."


def test_format_pii_list_formats_detection_objects_with_positions() -> None:
    """Detection objects are listed by category and position, never by their original value."""
    detection = PIIDetection(category=PIICategory.BSN, original_value="123456782", start_position=4, end_position=13)

    text = format_pii_list([detection])

    assert text == f"1. Type: {PIICategory.BSN.value}, Positie: 4-13"
    assert "123456782" not in text


def test_format_pii_list_formats_dicts_and_numbers_them() -> None:
    """Dict detections are numbered, with missing keys falling back to defaults."""
    text = format_pii_list([{"type": "naam", "text": "Jan"}, {}])

    assert text.splitlines() == ['1. Type: naam, Tekst: "Jan"', '2. Type: unknown, Tekst: ""']


@pytest.mark.parametrize(
    "response",
    ['{"a": 1}', 'Result:\n```json\n{"a": 1}\n```', 'Result:\n```\n{"a": 1}\n```', 'Sure! {"a": 1} Hope this helps.'],
    ids=["raw", "json-fence", "plain-fence", "embedded"],
)
def test_parse_json_response_extracts_object(response: str) -> None:
    """JSON is found in raw text, fenced blocks and prose-wrapped replies."""
    assert parse_json_response(response) == {"a": 1}


def test_parse_json_response_without_json_returns_error_with_raw_text() -> None:
    """A reply without any object yields an error dict that keeps the raw reply."""
    assert parse_json_response("no json here") == {"error": "No JSON found in response", "raw_response": "no json here"}


def test_parse_json_response_invalid_json_returns_parse_error() -> None:
    """Malformed JSON yields a parse error instead of raising."""
    result = parse_json_response("{not valid}")

    assert result["error"].startswith("JSON parse error")
    assert result["raw_response"] == "{not valid}"
