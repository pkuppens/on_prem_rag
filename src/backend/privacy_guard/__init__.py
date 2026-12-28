"""Privacy Guard Bounded Context.

Implements WBSO Knelpunt 2: Cloud LLM zonder privacylek (GDPR-safe Cloud).

This context holds the rules for redacting personal data:
- PII taxonomy and classification
- Replacement of detected values by placeholders

Reference: WBSO-AICM-2025-01 WP2 (07-2025)
"""

from backend.privacy_guard.domain.value_objects import (
    PII_TYPES,
    CloudSafety,
    PIICategory,
    PIIType,
)

__all__ = [
    "CloudSafety",
    "PIICategory",
    "PIIType",
    "PII_TYPES",
]
