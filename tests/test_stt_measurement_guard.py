"""Tests for the guard on numbers and units in corrected dictation.

As a GP I want a correction never to change a dose, value or unit,
so that my note says what I dictated.
Technical: the Ollama client is replaced by a fake that returns a chosen correction.
"""

import json
from unittest.mock import MagicMock

import pytest

from backend.stt.corrector import Corrector
from backend.stt.measurement_guard import measurements


def correct(dictated: str, model_says: str):
    """Run the corrector with a model that answers ``model_says``."""
    corrector = Corrector(model="test-model")
    corrector._client = MagicMock()
    reply = {"corrected_text": model_says, "edits": [{"original": "a", "corrected": "b"}], "confidence": 0.95}
    corrector._client.generate.return_value = {"response": json.dumps(reply)}
    return corrector.correct(dictated)


@pytest.mark.requirement("speech-to-text", "Changed measurement")
@pytest.mark.parametrize(
    "dictated, model_says",
    [
        ("HbA1c 58 millimol per mol", "HbA1c 58 mmol/L"),
        ("metformine 500 mg", "metformine 850 mg"),
        ("fentanyl 50 microgram", "fentanyl 50 mg"),
        ("temperatuur 38,4", "temperatuur 39,4"),
        ("2 keer per dag", "2 keer per week"),
        ("twee maal daags", "drie maal daags"),
        ("metformine 500 mg, gliclazide 80 mg", "metformine 80 mg, gliclazide 500 mg"),
        ("controle volgende week", "controle volgende week over 6 weken"),
        ("paracetamol 1000 milligram", "paracetamol milligram"),
    ],
    ids=["unit", "dose", "magnitude", "decimal", "period", "number word", "swapped", "added", "dropped"],
)
def test_changed_measurement_rejects_the_correction(dictated, model_says):
    """The dictated text is kept and the response says why."""
    result = correct(dictated, model_says)

    assert result.corrected_text == dictated
    assert result.edits_made == []
    assert result.correction_confidence == 0.0
    assert "changed numbers, units or periods" in result.rejected_reason


@pytest.mark.parametrize(
    "dictated, model_says",
    [
        ("HbA1c 58 millimol per mol", "HbA1c 58 mmol/mol"),
        ("omeprazol 20 miligram eenmaal daags", "omeprazol 20 mg éénmaal per dag"),
        ("temperatuur 38.4", "temperatuur 38,4"),
        ("10 microgram", "10 µg"),
        ("klachten van disurie sinds 3 dagen", "klachten van dysurie sinds 3 dagen"),
    ],
    ids=["unit notation", "unit spelling", "decimal comma", "micro sign", "spelling only"],
)
def test_respelled_measurement_is_accepted(dictated, model_says):
    """Writing the same value differently is a legitimate correction."""
    result = correct(dictated, model_says)

    assert result.corrected_text == model_says
    assert result.rejected_reason is None


def test_article_een_is_not_a_number():
    """ "een" is usually an article, so it does not count unless it is part of "eenmaal"."""
    assert measurements("een patiënt met een wond") == []
