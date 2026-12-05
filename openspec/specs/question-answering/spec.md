# question-answering Specification

## Purpose

Answers to a question about the ingested documents, with source references, at `POST /api/v1/qa` of the query service.
Implements SR-002, SR-004 and SSR-QRY-001
([system requirements](../../../docs/requirements/SYSTEM_REQUIREMENTS.md#sr-002--question-answering-with-sources)).

## Requirements

### Requirement: Answer with source references

`POST /api/v1/qa` SHALL answer a question from the retrieved chunks and SHALL return the answer, one source per retrieved
chunk, a confidence label, the number of chunks and their average similarity.

#### Scenario: Question with matching chunks

- **WHEN** a client posts a question for which chunks are retrieved
- **THEN** the response is 200 with the generated answer
- **AND** the language model received the question and the text and document name of every chunk

#### Scenario: Sources identify the passages

- **WHEN** an answer is returned
- **THEN** each source holds the document name, page, similarity score and a preview of the chunk, in retrieval order

#### Scenario: Long passage is shortened

- **WHEN** a source chunk is longer than 200 characters
- **THEN** its preview is the first 200 characters followed by `...`

#### Scenario: Confidence follows similarity

- **WHEN** the average similarity of the chunks is above 0.8, above 0.6, or lower
- **THEN** the confidence is `high`, `medium` or `low` respectively

#### Scenario: No matching chunks

- **WHEN** nothing is retrieved
- **THEN** the response is 200 with a fixed "no relevant information" answer, no sources and `low` confidence
- **AND** the language model is not called

### Requirement: Retrieval settings per question

A client SHALL be able to set the number of chunks (1 to 20), the similarity threshold (0 to 1) and the retrieval strategy
(`dense`, `sparse`, `hybrid` or `bm25`) per question.

#### Scenario: Settings reach retrieval

- **WHEN** a client posts a question with `top_k`, `similarity_threshold` and `strategy`
- **THEN** retrieval receives those values, with the strategy in lower case

#### Scenario: Default strategy

- **WHEN** no strategy is given
- **THEN** retrieval uses the strategy of the `RETRIEVAL_STRATEGY` setting

#### Scenario: Invalid request

- **WHEN** the question is missing or empty, or a setting is out of range or unknown
- **THEN** the response is 422 with an `application/problem+json` body, and nothing is retrieved

#### Scenario: Blank question

- **WHEN** the question holds only whitespace
- **THEN** the response is 400 with an `application/problem+json` body

### Requirement: Failures are reported

A failure SHALL produce an `application/problem+json` body, never an answer.

#### Scenario: Retrieval or generation fails

- **WHEN** retrieval or the language model raises an error
- **THEN** the response is 500 and the detail names the failure

#### Scenario: Model not installed

- **WHEN** the configured model is not available
- **THEN** the response is 503 and the detail holds the model name and how to remedy it

#### Scenario: Too many requests

- **WHEN** one client sends more than 120 requests within a minute
- **THEN** further requests get 429 with a `Retry-After` header, and other clients are still served
