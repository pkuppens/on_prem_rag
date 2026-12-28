"""Pattern redaction: what is masked, what is left alone and where it is only partial (#401).

Scenarios of openspec/specs/privacy-redaction/spec.md. All personal data is fictitious.
"""

from unittest.mock import patch

import pytest

from backend.query_service.adapters import privacy_guard
from backend.query_service.adapters.privacy_guard import PrivacyGuardAdapter


def redact(text: str) -> str:
    return PrivacyGuardAdapter().sanitize(text)[0]


@pytest.mark.requirement("privacy-redaction", "Titled name")
@pytest.mark.parametrize(
    "name",
    [
        "dhr. de Vries",
        "dhr. de vries",
        "dhr. J. de Vries",
        "dhr. Jan Bakker",
        "mevrouw de Groot-Janssen",
        "mevr. van der Berg",
        "De heer Van 't Hof",
        "mevrouw jansen",
        "Mw. Jansen",
        "mw. J. de Vries",
        "Dr. Jansen",
        "drs. Bakker",
        "Prof. Dr. de Groot",
        "Mr. Smit",
    ],
)
def test_titled_name_is_masked_whole(name):
    assert redact(f"{name} heeft koorts.") == "[PERSOON] heeft koorts."


@pytest.mark.requirement("privacy-redaction", "Age")
@pytest.mark.parametrize("age", ["72 jaar", "45-jarige", "leeftijd: 45", "leeftijd 45 jaar"])
def test_age_is_masked(age):
    assert redact(f"Man, {age}, met koorts") == "Man, [LEEFTIJD], met koorts"


@pytest.mark.requirement("privacy-redaction", "Street address")
@pytest.mark.parametrize(
    "address",
    ["Hoofdstraat 12", "Kerkweg 45a", "Kerkweg 45 a", "Van Goghplein 7", "Prins Hendrikkade 20", "Dr. Schaepmanstraat 12"],
)
def test_street_address_is_masked_without_touching_the_next_word(address):
    assert redact(f"Adres: {address} is bekend") == "Adres: [ADRES] is bekend"


@pytest.mark.requirement("privacy-redaction", "Phone number")
@pytest.mark.parametrize(
    "phone",
    ["06-12345678", "0612345678", "+31 6 1234 5678", "0031612345678", "+31 (0)6 12345678", "020-1234567", "(020) 123 45 67"],
)
def test_phone_number_is_masked_whole(phone):
    assert redact(f"Bel {phone} vandaag") == "Bel [TELEFOON] vandaag"


@pytest.mark.requirement("privacy-redaction", "Clinical text is kept")
@pytest.mark.parametrize("text", ["500 1000 2000", "ISBN 9780123456", "INR 0 10 20", "waarde 0.45 mmol"])
def test_numbers_that_are_not_phone_numbers_are_kept(text):
    assert redact(text) == text


@pytest.mark.requirement("privacy-redaction", "BSN")
@pytest.mark.parametrize(
    ("text", "expected"),
    [("BSN 123456782.", "BSN [BSN]."), ("code 12345678", "code 12345678"), ("code 1234567890", "code 1234567890")],
    ids=["nine", "eight", "ten"],
)
def test_bsn(text, expected):
    assert redact(text) == expected


@pytest.mark.requirement("privacy-redaction", "E-mail address")
@pytest.mark.parametrize(
    ("text", "expected"),
    [("Mail j.de-vries+x@zorg.example.org.", "Mail [EMAIL]."), ("controle @ 14:00", "controle @ 14:00")],
    ids=["address", "at-sign"],
)
def test_email_address(text, expected):
    assert redact(text) == expected


@pytest.mark.requirement("privacy-redaction", "Postal code")
@pytest.mark.parametrize(
    ("text", "expected"),
    [("Woont 1234 AB.", "Woont [REGIO]."), ("Woont 5678CD.", "Woont [REGIO]."), ("neemt 1000 mg in", "neemt 1000 mg in")],
    ids=["spaced", "compact", "dosage"],
)
def test_postal_code(text, expected):
    assert redact(text) == expected


@pytest.mark.requirement("privacy-redaction", "Patient number")
@pytest.mark.parametrize("number", ["patiëntnummer 12345", "patiëntnummer is 12345", "MRN: A123456", "dossiernr: 2024-001"])
def test_patient_number_is_masked(number):
    assert redact(f"Zie {number}.") == "Zie [PATIENTNR]."


@pytest.mark.requirement("privacy-redaction", "Date")
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Opname op 14 maart 2024", "Opname [DATUM]"),
        ("Klachten sinds 1 januari", "Klachten [DATUM]"),
        ("geboren op 14 februari 1953", "geboren op [GEBOORTEDATUM]"),
    ],
)
def test_date_gets_the_matching_placeholder(text, expected):
    assert redact(text) == expected


@pytest.mark.requirement("privacy-redaction", "Clinical text is kept")
@pytest.mark.parametrize(
    "text",
    ["1000 mg paracetamol", "in 2024 is gestart", "het dossier bevat niets", "de patiëntidentificatie ontbreekt", "3 dr. per dag"],
)
def test_clinical_text_is_kept(text):
    assert redact(text) == text


@pytest.mark.requirement("privacy-redaction", "Partial address")
def test_unknown_street_prefix_is_reported_without_the_text():
    redacted, metadata = PrivacyGuardAdapter().sanitize("Anne Frankstraat 3")

    assert redacted == "Anne [ADRES]"
    assert metadata["warnings"] == ["possible partial address"]


@pytest.mark.requirement("privacy-redaction", "Partial address")
def test_complete_redaction_has_no_warning():
    assert PrivacyGuardAdapter().sanitize("Adres: Van Goghplein 7")[1]["warnings"] == []


@pytest.mark.requirement("privacy-redaction", "Partial address")
def test_partial_address_logs_a_warning_without_the_address(monkeypatch):
    monkeypatch.delenv("PII_REDACTION_ENABLED", raising=False)
    monkeypatch.setenv("LLM_BACKEND", "openai")
    monkeypatch.delenv("LLM_MODEL", raising=False)

    with patch.object(privacy_guard.logger, "warning") as warning:
        privacy_guard.redact_for_cloud("Anne Frankstraat 3")

    warning.assert_called_once_with("Redaction before the cloud model may be incomplete", reason="possible partial address")
