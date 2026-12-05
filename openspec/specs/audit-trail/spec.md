# audit-trail Specification

## Purpose

The record of questions answered by the query service. Implements the audit part of SR-011 as decided in
[ADR 0001](../../../docs/adr/0001-security-controls-on-the-query-path.md). It is separate from the request log.

## Requirements

### Requirement: Questions leave an audit trail

Unless `AUDIT_TRAIL_ENABLED=false`, the query service SHALL append the steps of answering each question to the file
`AUDIT_TRAIL_PATH`, grouped by a query identifier.

#### Scenario: Answered question

- **WHEN** a question is answered through the question or chat routes
- **THEN** the trail holds a question, a retrieval and an answer event with one query identifier

#### Scenario: Answer without retrieval

- **WHEN** a direct chat answer is streamed
- **THEN** the trail holds a question and an answer event

#### Scenario: Failed step

- **WHEN** retrieval or generation fails
- **THEN** the trail holds an error event with the stage and the type of the error

#### Scenario: Switched off

- **WHEN** `AUDIT_TRAIL_ENABLED=false`
- **THEN** nothing is recorded

#### Scenario: Trail cannot be written

- **WHEN** the file cannot be written
- **THEN** the question is still answered and the failure is logged

### Requirement: The trail holds no content

Audit events SHALL hold digests, counts and codes, and SHALL NOT hold the text of questions, answers or documents,
document names, user names or error messages.

#### Scenario: No text or names

- **WHEN** a question is answered
- **THEN** the trail contains none of the question, the answer, the passages or the document names

#### Scenario: Signed-in user

- **WHEN** a signed-in user asks a question
- **THEN** the events hold a digest of the user name and the user's role
