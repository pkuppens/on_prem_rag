# document-ingestion Specification

## Purpose

Uploading documents to the query service for processing, at `POST /api/v1/documents`. Implements SR-001, SR-004 and
SSR-DOC-001 ([system requirements](../../../docs/requirements/SYSTEM_REQUIREMENTS.md#sr-001--document-ingestion)).

## Requirements

### Requirement: Single file upload

`POST /api/v1/documents` SHALL store the file of the multipart field `file` and start processing it in the background.

#### Scenario: New document

- **WHEN** a client uploads a supported, non-empty file
- **THEN** the response is 201, the file is stored under its name, and processing is started for it

#### Scenario: Content already indexed

- **WHEN** a file is uploaded whose content is already indexed with the same embedding model
- **THEN** the response is 200 with `created: false`, and nothing is stored or processed

#### Scenario: Rejected upload

- **WHEN** the field is missing, the file is empty or its type is unsupported
- **THEN** the response is 400 or 422 with an `application/problem+json` body, and nothing is stored

#### Scenario: Unknown parameter set

- **WHEN** a file is uploaded with a parameter set name that does not exist
- **THEN** it is accepted and processed with the default parameter set

### Requirement: Multi file upload

`POST /api/v1/documents?async=true` SHALL accept up to 10 files in the multipart field `files`, store the valid ones in a
task folder, report each rejected file with its reason, and start processing the accepted ones.

#### Scenario: Valid and invalid files together

- **WHEN** a client uploads valid and invalid files in one request
- **THEN** the response lists the accepted files and the rejected files with a reason each, and a task identifier

#### Scenario: Task status

- **WHEN** a client requests `/api/v1/documents/tasks/{task_id}` for that identifier
- **THEN** the response reports the status of the task; an unknown identifier gives 404

#### Scenario: Too many files

- **WHEN** more than 10 files, or no `files` field, are sent
- **THEN** the response is 400 and nothing is stored

### Requirement: Uploads stay within bounds

Both upload forms SHALL refuse file names that could leave the upload folder, and files above 100 MB.

#### Scenario: Unsafe file name

- **WHEN** a file name holds a path separator or `..`
- **THEN** the file is rejected and nothing is written

#### Scenario: File too large

- **WHEN** a file is larger than 100 MB
- **THEN** the file is rejected and nothing is written
