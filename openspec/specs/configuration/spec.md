# configuration Specification

## Purpose

Choosing how documents are processed and where their vectors are kept. Implements SR-006 and SSR-VEC-003
([system requirements](../../../docs/requirements/SYSTEM_REQUIREMENTS.md#sr-006--configurable-models)). The language model
backend is specified in [llm-gateway](../llm-gateway/spec.md).

## Requirements

### Requirement: Parameter sets

The system SHALL offer named parameter sets covering chunking, embedding, language model and retrieval, one of them the
default.

#### Scenario: Sets are listed

- **WHEN** a client requests `GET /api/v1/parameter-sets`
- **THEN** the response names the default set and describes every set

#### Scenario: Every offered set is valid

- **WHEN** an offered set is validated
- **THEN** it has no errors

#### Scenario: Invalid values

- **WHEN** a set holds a value out of range, such as an overlap not smaller than the chunk size
- **THEN** validation names each offending value

#### Scenario: Unknown name

- **WHEN** a set that does not exist is asked for
- **THEN** the default set is used

### Requirement: Vector store location

Writing and searching SHALL use the vector store named by the environment, read each time a store is configured.

#### Scenario: Defaults

- **WHEN** nothing is set
- **THEN** a local store in `data/chroma` with the collection `documents` is used

#### Scenario: Overrides

- **WHEN** `CHROMA_PERSIST_DIR`, `CHROMA_COLLECTION`, `CHROMA_HOST` or `CHROMA_PORT` are set
- **THEN** the configuration holds those values

#### Scenario: Legacy directory setting

- **WHEN** only `PERSIST_DIRECTORY` is set
- **THEN** it names the store directory; `CHROMA_PERSIST_DIR` takes precedence when both are set

#### Scenario: Invalid port

- **WHEN** `CHROMA_PORT` is not a number
- **THEN** configuring the store fails with an error naming the value

### Requirement: The embedding model can be switched

One deployment SHALL use one embedding model for upload and questions: `EMBEDDING_MODEL`, or the model of the default
parameter set. It is stored in a collection of its own when selected.

#### Scenario: Selected model

- **WHEN** `EMBEDDING_MODEL` is set
- **THEN** every parameter set names that model and the collection name includes it

#### Scenario: No selection

- **WHEN** `EMBEDDING_MODEL` is not set
- **THEN** every parameter set names the model of the default set and the collection name is unchanged

#### Scenario: A document is found with any parameter set

- **WHEN** a document is uploaded with one parameter set and a question is asked with another
- **THEN** both use the same embedding model, so the document can be found
