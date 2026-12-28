"""Privacy Guard Value Objects.

Defines the PII taxonomy and cloud-safety classification model.

Cloud-Safety Criterion: TRACEABILITY
- Can this data point be used to identify a specific individual?
- Direct identifiers: NEVER cloud-safe (name, BSN, exact DoB)
- Quasi-identifiers: Cloud-safe AFTER transformation (age→decade)
- Non-PII: Cloud-safe as-is (symptoms, medication names)

Threat Model:
- Eavesdroppers on communication channel
- Cloud provider conversation history storage
- Both are mitigated by ensuring no traceable PII in transmitted queries

Reference: WBSO-AICM-2025-01 Knelpunt 2 (AVG-veilig)
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from hashlib import sha256


class PIICategory(Enum):
    """Classification of personally identifiable information.

    Categories are organized by identifiability:
    - Direct identifiers: Uniquely identify a person on their own
    - Quasi-identifiers: May identify when combined with other data
    """

    # DIRECT IDENTIFIERS - uniquely identify a person
    NAME = "name"
    BSN = "bsn"
    DOB_EXACT = "dob_exact"
    ADDRESS = "address"
    PHONE = "phone"
    EMAIL = "email"
    PATIENT_ID = "patient_id"

    # QUASI-IDENTIFIERS - may identify when combined
    AGE_EXACT = "age_exact"
    POSTAL_CODE = "postal_code"
    DATE_SPECIFIC = "date_specific"


class CloudSafety(Enum):
    """Cloud transmission safety classification."""

    NEVER = "never"  # Must NEVER go to cloud (direct PII)
    AFTER_TRANSFORM = "transform"  # Safe after anonymization
    SAFE = "safe"  # Can go to cloud as-is


@dataclass(frozen=True)
class PIIType:
    """Definition of a PII type with detection and transformation rules.

    Each PII type defines:
    - How to detect it (regex pattern)
    - Whether it can ever go to cloud (cloud_safety)
    - How to transform it for cloud transmission (transform token)
    """

    category: PIICategory
    cloud_safety: CloudSafety
    description: str
    examples: tuple[str, ...]
    pattern: str | None  # Regex pattern for detection
    transform_token: str  # Replacement token for anonymization

    def matches(self, text: str) -> list[re.Match]:
        """Find all matches of this PII type in text."""
        if self.pattern is None:
            return []
        return list(re.finditer(self.pattern, text, re.IGNORECASE))


# Building blocks for the patterns. Matching ignores case; ``(?-i:...)`` marks the parts where a capital is required.
_PARTICLES = r"(?:(?:van|de|den|der|het|ter|ten|te|'t)[ \t]+)*"
_WORD_REST = r"[^\W\d_]*(?:['’-][^\W\d_]+)*"
_CAPITAL = r"(?-i:[A-ZÀ-ÖØ-Þ])"
_MONTHS = r"(?:januari|februari|maart|april|mei|juni|juli|augustus|september|oktober|november|december)"

# "dr." also means drops and "Dr." starts street names, so these titles need a name (capital or particle) that is not a
# street with a house number.
_NAME_AHEAD = r"(?=\s*(?:(?-i:[A-ZÀ-ÖØ-Þ])|(?:van|de|den|der|ter|ten|te|'t)[ \t]))"
_NO_STREET_AHEAD = r"(?!\s*[^\W\d_]*(?:straat|weg|laan|plein|gracht|singel|kade|dijk|pad|hof|steeg|dreef|park|markt)[ \t]+\d)"
_TITLE = r"(?:\b(?:dhr\.|mevr\.|mw\.|de heer|mevrouw)|\b(?:dr|drs|prof|mr)\." + _NAME_AHEAD + _NO_STREET_AHEAD + r")"

# A title, then initials, particles and one word in any case, then any further capitalised words. Over-masks a capitalised
# word that follows the name, which is preferred over leaking a second surname.
_NAME_PATTERN = (
    r"(?:" + _TITLE + r"\s*)+"
    r"(?:[A-Z]\.[ \t]*)*" + _PARTICLES + r"[^\W\d_]" + _WORD_REST + r"(?:[ \t]+" + _PARTICLES + _CAPITAL + _WORD_REST + r")*"
)

# Only known first parts of a street name: any capitalised word would also swallow "Woont" in "Woont Kerkweg 4".
_STREET_PREFIX = (
    r"(?:(?-i:Van|De|Den|Der|Het|Sint|St\.|Prins|Prinses|Koning|Koningin|Burgemeester|Professor|Prof\.|Dr\.)[ \t]+"
    + _PARTICLES
    + r")*"
)

# PII Type Registry - defines all PII types and how to handle them. Patterns are applied in this order.
PII_TYPES: dict[PIICategory, PIIType] = {
    PIICategory.NAME: PIIType(
        category=PIICategory.NAME,
        cloud_safety=CloudSafety.NEVER,
        description="Personal names including first, last, maiden names",
        examples=("Jan de Vries", "mevr. Jansen", "dhr. Bakker"),
        pattern=_NAME_PATTERN,
        transform_token="[PERSOON]",
    ),
    PIICategory.BSN: PIIType(
        category=PIICategory.BSN,
        cloud_safety=CloudSafety.NEVER,
        description="Dutch Burgerservicenummer (9 digits, 11-proof)",
        examples=("123456789", "BSN: 987654321"),
        # Basic 9-digit pattern; real implementation needs 11-proof validation
        pattern=r"\b\d{9}\b",
        transform_token="[BSN]",
    ),
    PIICategory.DATE_SPECIFIC: PIIType(
        category=PIICategory.DATE_SPECIFIC,
        cloud_safety=CloudSafety.AFTER_TRANSFORM,
        description="Specific dates that could identify events",
        examples=("op 14 maart 2024", "sinds 1 januari"),
        pattern=r"(?<!geboren )\b(?:op|sinds|vanaf|tot)\s+\d{1,2}\s+" + _MONTHS + r"(?:\s+\d{4})?\b",
        transform_token="[DATUM]",  # Transform to relative or season
    ),
    PIICategory.DOB_EXACT: PIIType(
        category=PIICategory.DOB_EXACT,
        cloud_safety=CloudSafety.NEVER,
        description="Exact date of birth",
        examples=("14 februari 1953", "1953-02-14", "14-02-1953"),
        # Matches common Dutch date formats
        pattern=(
            r"\b(?:"
            r"\d{1,2}[-/\s](?:januari|februari|maart|april|mei|juni|juli|augustus|"
            r"september|oktober|november|december)[-/\s]\d{4}"
            r"|\d{1,2}[-/]\d{1,2}[-/]\d{4}"
            r"|\d{4}[-/]\d{1,2}[-/]\d{1,2})\b"
        ),
        transform_token="[GEBOORTEDATUM]",
    ),
    PIICategory.ADDRESS: PIIType(
        category=PIICategory.ADDRESS,
        cloud_safety=CloudSafety.NEVER,
        description="Street address with house number",
        examples=("Hoofdstraat 123", "Kerkweg 45a", "Van Goghplein 7"),
        # Matches Dutch street name patterns
        pattern=(
            _STREET_PREFIX
            + r"[A-Z][a-zA-Z]+(?:straat|weg|laan|plein|gracht|singel|kade|dijk|pad|hof|steeg|dreef|park|markt)"
            + r"\s+\d+(?:[ \t]?[a-zA-Z]\b)?"
        ),
        transform_token="[ADRES]",
    ),
    PIICategory.POSTAL_CODE: PIIType(
        category=PIICategory.POSTAL_CODE,
        cloud_safety=CloudSafety.AFTER_TRANSFORM,
        description="Dutch postal code (4 digits + 2 letters)",
        examples=("1234 AB", "5678CD"),
        # Lowercase units and short words after four digits ("1000 mg", "2024 is") are not postal codes
        pattern=r"\b\d{4}\s?(?!(?-i:mg|ml|kg|iu|ie|is|in|en|of|op|om|te|na)\b)[A-Z]{2}\b",
        transform_token="[REGIO]",  # Transform to first 2 digits only
    ),
    PIICategory.PHONE: PIIType(
        category=PIICategory.PHONE,
        cloud_safety=CloudSafety.NEVER,
        description="Dutch phone number",
        examples=("06-12345678", "+31 6 1234 5678", "020-1234567"),
        # Nine digits after the national 0 or the country code; never starting inside another number.
        pattern=r"(?<![\w+])(?:(?:\+31|0031)(?:[ -]?\(0\))?|\(?0)(?:\)?[ -]?\d){9}(?!\d)",
        transform_token="[TELEFOON]",
    ),
    PIICategory.EMAIL: PIIType(
        category=PIICategory.EMAIL,
        cloud_safety=CloudSafety.NEVER,
        description="Email address",
        examples=("jan@example.nl", "patient@gmail.com"),
        pattern=r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
        transform_token="[EMAIL]",
    ),
    PIICategory.AGE_EXACT: PIIType(
        category=PIICategory.AGE_EXACT,
        cloud_safety=CloudSafety.AFTER_TRANSFORM,
        description="Exact age - can be generalized to decade",
        examples=("72 jaar", "leeftijd: 45", "45-jarige"),
        # A duration ("10 jaar diabetes") looks the same as an age and is masked too
        pattern=(
            r"\b(?:leeftijd[ \t]*:?[ \t]*\d{1,3}\b(?:[\s-]*(?:jaar|jarige?)\b)?"
            r"|\d{1,3}[\s-]*(?:jaar|jarige?)\b)"
        ),
        transform_token="[LEEFTIJD]",  # Transform to decade: 72 → "70+"
    ),
    PIICategory.PATIENT_ID: PIIType(
        category=PIICategory.PATIENT_ID,
        cloud_safety=CloudSafety.NEVER,
        description="Patient or medical record number",
        examples=("patiëntnummer 12345", "MRN: A123456"),
        # The number must contain a digit, so "dossier bevat" is left alone
        pattern=r"(?:pati[eë]nt(?:nummer|id|nr)|MRN|dossier(?:nummer|nr)?)[:\s]*(?:is[ \t]+)?[A-Za-z-]*\d[A-Za-z0-9-]*",
        transform_token="[PATIENTNR]",
    ),
}


def hash_text(text: str) -> str:
    """Create SHA-256 hash of text for audit correlation."""
    return sha256(text.encode("utf-8")).hexdigest()
