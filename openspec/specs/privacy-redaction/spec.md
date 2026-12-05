# privacy-redaction Specification

## Purpose

Redaction of personal data before the query service sends a prompt to a cloud language model, as decided in
[ADR 0001](../../../docs/adr/0001-security-controls-on-the-query-path.md).

Detection is by pattern (titled names, BSN-like numbers, dates, street addresses, postal codes, Dutch phone numbers,
e-mail addresses, ages, patient numbers). It reduces what leaves the premises and does not guarantee that no personal
data does: a name without a title, for example, is not recognised. `DATA_SOVEREIGNTY_MODE=strict` rules out cloud
models altogether.

## Requirements

### Requirement: Cloud prompts are redacted

When `LLM_BACKEND` names a cloud backend, the query service SHALL replace detected personal data in the whole prompt
(question, history and passages), unless `PII_REDACTION_ENABLED=false`.

#### Scenario: Cloud model

- **WHEN** a question is asked through the question or chat routes with a cloud backend
- **THEN** the model receives placeholders instead of the detected personal data

#### Scenario: Local model

- **WHEN** the backend is local
- **THEN** the prompt is sent unchanged

#### Scenario: Switched off

- **WHEN** `PII_REDACTION_ENABLED=false`
- **THEN** the prompt is sent unchanged
