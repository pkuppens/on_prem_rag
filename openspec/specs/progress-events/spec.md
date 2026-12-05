# progress-events Specification

## Purpose

Real-time progress of document processing on the WebSocket `/ws/upload-progress` of the query service, as consumed by the
web client. Supports SR-001 and SR-004
([system requirements](../../../docs/requirements/SYSTEM_REQUIREMENTS.md#sr-001--document-ingestion)).

## Requirements

### Requirement: Progress updates

Every progress event SHALL reach every connected client as a `progress_update` message with `file_id`, `progress`,
`message`, `timestamp`, `isComplete` and `error`.

#### Scenario: Processing step

- **WHEN** a file advances to a percentage below 100
- **THEN** each connected client receives the update with `isComplete` false and `error` null

#### Scenario: Completion

- **WHEN** a file reaches 100
- **THEN** the update has `isComplete` true

#### Scenario: Failure

- **WHEN** a file reports progress -1
- **THEN** the update carries the failure message in `error`

#### Scenario: Disconnected client

- **GIVEN** one of two clients has disconnected
- **WHEN** a file advances
- **THEN** the remaining client still receives the update

### Requirement: State on connection

A client that connects while files are being processed SHALL first receive an `initial_state` message mapping each active
file to its percentage. Finished and failed files SHALL NOT be listed.

#### Scenario: Connect during processing

- **GIVEN** one file in progress, one finished and one failed
- **WHEN** a client connects
- **THEN** it receives `initial_state` listing only the file in progress

### Requirement: Keep-alive

The server SHALL answer pings and SHALL keep the connection open on messages it does not understand.

#### Scenario: Ping

- **WHEN** a client sends `ping`, or a JSON message of type `ping` with a timestamp
- **THEN** it receives `pong`, as text or as JSON with the same timestamp respectively

#### Scenario: Unknown message

- **WHEN** a client sends something else
- **THEN** the connection stays open
