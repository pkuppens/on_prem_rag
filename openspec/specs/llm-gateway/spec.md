# llm-gateway Specification

## Purpose

Selecting and calling the language model backend. Implements SR-006, SR-009 and SSR-LLM-002
([system requirements](../../../docs/requirements/SYSTEM_REQUIREMENTS.md#sr-006--configurable-models)).

## Requirements

### Requirement: Backend and model from configuration

The backend SHALL be chosen with `LLM_BACKEND` (default `ollama`) and the model with `LLM_MODEL`, else with the model
setting of that backend, else with its default.

#### Scenario: Default is local

- **WHEN** nothing is configured
- **THEN** requests go to Ollama on the local host with the default model

#### Scenario: Model precedence

- **WHEN** `LLM_MODEL` and a backend specific model setting are both set
- **THEN** `LLM_MODEL` is used

#### Scenario: Unknown backend

- **WHEN** `LLM_BACKEND` names an unsupported backend
- **THEN** configuration fails with a message listing the supported ones

### Requirement: Completion

The gateway SHALL send the prompt to the configured backend and return or stream its answer.

#### Scenario: Complete answer

- **WHEN** an answer is requested
- **THEN** the configured model and server receive the prompt and the trimmed answer is returned

#### Scenario: Streamed answer

- **WHEN** a streamed answer is requested
- **THEN** the content pieces are passed on in order, as the backend delivers them

#### Scenario: Backend failure

- **WHEN** the backend fails or returns no answer
- **THEN** a `RuntimeError` naming the failure is raised

#### Scenario: Model not installed

- **WHEN** the Ollama server does not have the configured model
- **THEN** the failure names the model, and the query API answers 503 with the way to get it

### Requirement: Health check

The gateway SHALL report whether the configured backend can be used.

#### Scenario: Server with a base address

- **WHEN** the health of a backend with a server address is checked
- **THEN** it is healthy only if that server lists its models, and no completion is requested

#### Scenario: Hosted backend

- **WHEN** the health of a backend without a server address is checked
- **THEN** it is healthy only if a one-token completion succeeds

### Requirement: Strict data sovereignty

With `DATA_SOVEREIGNTY_MODE=strict` the system SHALL refuse a backend whose requests leave the premises.

#### Scenario: External backend refused

- **WHEN** strict mode is on and the backend is `openai`, `anthropic`, `azure`, `gemini` or `huggingface`
- **THEN** startup fails

#### Scenario: Local backend allowed

- **WHEN** strict mode is on and the backend is `ollama`
- **THEN** startup succeeds

#### Scenario: Strict mode off

- **WHEN** strict mode is not set
- **THEN** every supported backend is allowed
