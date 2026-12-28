# question-answering Specification

## Purpose

Answers to a question about the ingested documents, with source references, at `POST /api/v1/qa` and in conversation at
`/api/v1/chat` of the query service.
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
- **THEN** the response is 500 and the detail reports an internal error without the exception text

#### Scenario: Model not installed

- **WHEN** the configured model is not available
- **THEN** the response is 503 and the detail holds the model name and how to remedy it

#### Scenario: Too many requests

- **WHEN** one client sends more than 120 requests within a minute
- **THEN** further requests get 429 with a `Retry-After` header, and other clients are still served

### Requirement: Answer in conversation

`POST /api/v1/chat` SHALL answer the last user message from retrieved chunks, taking the earlier messages into account,
and SHALL return the same fields as a question.

#### Scenario: Follow-up question

- **WHEN** a client posts a conversation ending in a user message
- **THEN** retrieval searches for that message and the language model also receives the earlier messages
- **AND** the response holds the answer with its sources

#### Scenario: Conversation without a question

- **WHEN** there are no messages, the last one is not from the user, or it is blank
- **THEN** the request is rejected and nothing is retrieved

#### Scenario: Nothing relevant in conversation

- **WHEN** nothing is retrieved
- **THEN** the response is the fixed "no relevant information" answer and the language model is not called

#### Scenario: Chat failure

- **WHEN** retrieval or the language model fails, or the model is not installed
- **THEN** the response is 500, or 503 with remediation for a missing model

#### Scenario: Retrieval settings in conversation

- **WHEN** a client sends `strategy` and `params_name` with a conversation
- **THEN** retrieval uses them

### Requirement: Streamed conversation

`POST /api/v1/chat/stream` SHALL send server-sent events: the sources, then the answer as it is generated, then `done`.

#### Scenario: Streamed answer with sources

- **WHEN** a client posts a conversation to the stream route
- **THEN** it receives a `sources` event, one `token` event per generated piece and a final `done`

#### Scenario: Provider without streaming

- **WHEN** the provider cannot stream
- **THEN** the whole answer arrives in one `answer` event

#### Scenario: Direct mode

- **WHEN** `direct` is true
- **THEN** nothing is retrieved, the language model receives the message with the recent conversation, and its pieces are streamed

#### Scenario: Failure during a stream

- **WHEN** retrieval or generation fails after the stream has started
- **THEN** an `error` event reports an internal error without the exception text and `done` still follows

### Requirement: Medical conversation

With `CHAT_PERSONA=medical` (default `general`) the chat routes SHALL instruct the language model to answer only from the
retrieved passages, to say when they do not hold the answer, and to refer urgent symptoms to emergency services or a
clinician. Whether a model follows the instructions is not guaranteed. `POST /api/v1/qa` is not affected.

#### Scenario: Answer from sources only

- **WHEN** the retrieved chunks do not contain the answer
- **THEN** the model is instructed to say so and not to guess

#### Scenario: Urgent symptoms

- **WHEN** the user describes symptoms that suggest an emergency
- **THEN** the model is instructed to advise contacting emergency services or a clinician

#### Scenario: Urgent advice without sources

- **WHEN** nothing is retrieved
- **THEN** the fixed answer also advises what to do when the matter is urgent

#### Scenario: Identifiers in a question

- **WHEN** a message holds a BSN or a titled name and the model is a cloud model
- **THEN** it is redacted before leaving the system ([privacy-redaction](../privacy-redaction/spec.md), with its limitations)

#### Scenario: No direct answers

- **WHEN** a client asks for `direct` mode
- **THEN** the response is 400 and the model is not called

#### Scenario: Unknown persona

- **WHEN** `CHAT_PERSONA` has another value
- **THEN** the service reports the setting instead of answering with the general behaviour

### Requirement: Chat in the frontend

The React frontend SHALL hold a multi-turn conversation through `POST /api/v1/chat/stream`, with the selected parameter
set. The conversation is not saved.

#### Scenario: Follow-up question in the frontend

- **WHEN** a user asks a question, then a follow-up that refers to the first answer
- **THEN** the request carries the earlier messages and the answer streams in with its sources

#### Scenario: New conversation

- **WHEN** the user starts a new conversation
- **THEN** the earlier messages are no longer sent

#### Scenario: Stream error

- **WHEN** the stream reports an `error` event
- **THEN** the chat shows an error message and the user can send again
