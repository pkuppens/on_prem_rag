# privacy-redaction Specification

## Purpose

Redaction of personal data before the query service sends a prompt to a cloud language model, as decided in
[ADR 0001](../../../docs/adr/0001-security-controls-on-the-query-path.md).

Detection is by pattern (titled names, BSN-like numbers, dates, street addresses, postal codes, Dutch phone numbers,
e-mail addresses, ages, patient numbers). It reduces what leaves the premises and does not guarantee that no personal
data does. `DATA_SOVEREIGNTY_MODE=strict` rules out cloud models altogether.

Known limitations:

- A name without a title is not recognised, nor are `meneer`, a title without its period, or English titles other than
  `Mr.`, and English ages. After `dr.`, `drs.`, `prof.` and `mr.` the name needs a capital or a particle.
- A capitalised word after a titled name is masked with it.
- A street name with an unknown first part (`Anne Frankstraat`) is masked only partly; a warning is logged.
- A duration (`10 jaar`) is masked like an age; any 9 digits count as a BSN, and a BSN written with dots is not found.
- Four digits before two capitals (`2023 IU`) are masked as a postal code.
- Phone numbers outside the Netherlands are not recognised.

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

### Requirement: Detected formats are masked whole

Redaction SHALL replace the whole of a detected value with the placeholder of its category, and SHALL leave the
surrounding clinical text unchanged.

#### Scenario: Titled name

- **WHEN** a name follows `dhr.`, `mevr.`, `mw.`, `de heer`, `mevrouw`, `dr.`, `drs.`, `prof.` or `mr.`, also stacked, with or without initials, particles or a second surname
- **THEN** the whole name is replaced

#### Scenario: Age

- **WHEN** an age is written as `72 jaar`, `45-jarige` or `leeftijd: 45`
- **THEN** it is replaced

#### Scenario: Street address

- **WHEN** a street name with a house number is present, including known first parts such as `Van` or `Prins`
- **THEN** it is replaced and the next word is unchanged

#### Scenario: Partial address

- **WHEN** a capitalised word remains in front of a replaced address
- **THEN** a warning is reported without the text

#### Scenario: BSN

- **WHEN** a number of nine digits stands on its own
- **THEN** it is replaced, and numbers of eight or ten digits are not treated as a BSN

#### Scenario: E-mail address

- **WHEN** an e-mail address is present
- **THEN** it is replaced, and an `@` in other text is unchanged

#### Scenario: Postal code

- **WHEN** a Dutch postal code is present, with or without a space
- **THEN** it is replaced, and a dosage such as `1000 mg` is unchanged

#### Scenario: Phone number

- **WHEN** a Dutch phone number is written in national, `(020)`, `+31` or `0031` form
- **THEN** it is replaced whole

#### Scenario: Patient number

- **WHEN** a patient or record number follows its label
- **THEN** the number is replaced

#### Scenario: Date

- **WHEN** a date follows `op`, `sinds`, `vanaf` or `tot`, or is a date of birth
- **THEN** it gets the date or date-of-birth placeholder

#### Scenario: Clinical text is kept

- **WHEN** the text holds dosages, years or words such as `dossier` without a number
- **THEN** it is unchanged
