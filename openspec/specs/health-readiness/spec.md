# health-readiness Specification

## Purpose

Health and readiness signals of the query service, for container orchestration and operators.
Implements SR-008 and SSR-API-002 ([system requirements](../../../docs/requirements/SYSTEM_REQUIREMENTS.md#sr-008--health-and-readiness)).

## Requirements

### Requirement: Liveness without dependency checks

The query service SHALL answer `GET /health` and `GET /api/v1/health` with status 200 and `{"status": "ok"}` without
checking any dependency.

#### Scenario: Root liveness

- **WHEN** a client requests `GET /health`
- **THEN** the response is 200 with `{"status": "ok"}`

#### Scenario: Liveness while dependencies are down

- **GIVEN** the vector store and the LLM provider are unavailable
- **WHEN** a client requests `GET /health` or `GET /api/v1/health`
- **THEN** the response is 200 with `{"status": "ok"}`

### Requirement: Deep health rollup

`GET /api/v1/health?deep=true` SHALL report a status per component (`database`, `llm`, `vector`, `auth`, `websocket`) and
an overall status that is `ok` only when no component reports an error. The response status SHALL be 200 in both cases.

#### Scenario: All components healthy

- **WHEN** the vector store and the LLM provider are available
- **THEN** the overall status is `ok`
- **AND** the `llm` component names the configured backend

#### Scenario: LLM provider unhealthy

- **WHEN** the LLM provider reports that it is not healthy
- **THEN** the overall status is `degraded` and the `llm` component is `error`

#### Scenario: Vector store unavailable

- **WHEN** the vector store cannot be opened
- **THEN** the overall status is `degraded`
- **AND** the `database` and `vector` components are `error` with the failure in `detail`

#### Scenario: Invalid LLM configuration

- **WHEN** the LLM configuration cannot be loaded
- **THEN** the overall status is `degraded` and the `llm` component is `error` with the failure in `detail`

### Requirement: Component readiness

`GET /api/v1/health/database`, `/api/v1/health/vector` and `/api/v1/health/llm` SHALL answer 200 when the component is
available and 503 with an `application/problem+json` body when it is not.

#### Scenario: Vector store available

- **WHEN** the vector store can be opened
- **THEN** the `database` and `vector` endpoints answer 200

#### Scenario: Vector store not available

- **WHEN** the vector store cannot be opened
- **THEN** the `database` and `vector` endpoints answer 503 with the failure in `detail`

#### Scenario: LLM provider ready

- **WHEN** the LLM provider reports that it is healthy
- **THEN** the `llm` endpoint answers 200 and names the configured backend

#### Scenario: LLM provider not ready

- **WHEN** the LLM provider reports that it is not healthy, or its configuration is invalid
- **THEN** the `llm` endpoint answers 503 with the reason in `detail`

### Requirement: Auth and websocket components are not probed

The `auth` and `websocket` components SHALL report `ok` whenever the query service answers. They are placeholders and are
not evidence that the auth service or a websocket connection works.

#### Scenario: Placeholder components

- **WHEN** a client requests `GET /api/v1/health/auth` or `GET /api/v1/health/websocket`
- **THEN** the response is 200 with `{"status": "ok"}`
