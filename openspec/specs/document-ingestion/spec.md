# document-ingestion Specification

## Purpose

The life of a document in the query service, under `/api/v1/documents`: upload, processing into searchable chunks,
listing, fetching and deletion. Implements SR-001, SR-004, SR-005 and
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

### Requirement: Processing makes a document searchable

An uploaded document SHALL be split into chunks and stored with their embeddings, each chunk keeping the document name and
page it came from.

#### Scenario: Processed document is searchable

- **WHEN** a document has been processed
- **THEN** retrieval over the same store finds its text with its document name and page

#### Scenario: Pages without text

- **WHEN** a document has pages without text
- **THEN** only chunks with text are stored, each with the embedding of its own text and its own page number

#### Scenario: Same name, different type

- **WHEN** two documents differ only in file extension
- **THEN** both are stored

#### Scenario: New version of a document

- **WHEN** a file is uploaded again under the same name with new content
- **THEN** the chunks of the old content are replaced

#### Scenario: Duplicate is not indexed twice

- **WHEN** content that is already indexed is uploaded under another name
- **THEN** no chunks are added

#### Scenario: Index survives a restart

- **WHEN** the vector store is opened again
- **THEN** the stored chunks are still there

#### Scenario: Processing fails

- **WHEN** a file cannot be read, or embedding any of its chunks fails
- **THEN** progress -1 is reported for the file and none of its chunks are stored

### Requirement: URL ingestion stays outside the server's network

Ingestion from a URL SHALL fetch only http(s) addresses that are public, unless the host is allowed explicitly with
`INGEST_URL_ALLOWED_PRIVATE_HOSTS`.

#### Scenario: Internal address

- **WHEN** the URL, or a redirect from it, points to a loopback, link-local or private address
- **THEN** the response is 400 and the address is not requested

#### Scenario: Allowed internal host

- **WHEN** the host is listed as allowed
- **THEN** the document is downloaded

#### Scenario: Checked address

- **WHEN** a public URL is downloaded
- **THEN** the request goes to the address that was checked, under the original host name

### Requirement: Stored documents are managed

A client SHALL be able to list, fetch and delete stored documents.

#### Scenario: Listed documents

- **WHEN** documents have been uploaded with either upload form
- **THEN** each is listed, and its content can be fetched by the listed name

#### Scenario: Fetch content

- **WHEN** a client fetches a text document
- **THEN** it receives the stored bytes, or plain text on request

#### Scenario: No plain text

- **WHEN** plain text is requested for a type without text extraction
- **THEN** the response is 400

#### Scenario: Unknown or unsafe document

- **WHEN** the name is unknown, or could point outside the upload folder
- **THEN** fetching and deleting answer 404 or 400 respectively

#### Scenario: Deleted document is gone

- **WHEN** a client deletes a document
- **THEN** its file and its chunks are removed, and other documents stay
