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

### Requirement: Embedding models can be compared

Parameter sets MAY name different embedding models, so that models can be compared on speed and accuracy: does model X
answer faster than Y, and does that cost accuracy? The trade-off is made from those measurements, not fixed per
deployment. Vectors of different models cannot be compared with each other, so models SHALL be kept apart: each model
has a collection of its own, and a document is found only through the model it was uploaded with.

#### Scenario: Selected model

- **WHEN** `EMBEDDING_MODEL` is set
- **THEN** every parameter set names that model and its collection name includes it

#### Scenario: No selection

- **WHEN** `EMBEDDING_MODEL` is not set
- **THEN** parameter sets keep their own models and the collection name is unchanged

#### Scenario: Every model has a collection of its own

- **WHEN** the collection of each embedding model is asked for
- **THEN** the names differ, and the model of the default set keeps the plain `CHROMA_COLLECTION` name, so documents stored
  before models were separated stay reachable

#### Scenario: Models are used side by side

- **WHEN** the same document is uploaded with parameter sets of different embedding models
- **THEN** each model embeds it and stores it in its own collection, none is skipped as a duplicate of the other

#### Scenario: A question searches the model it asks with

- **WHEN** a question names a parameter set
- **THEN** it searches only the collection of that set's embedding model; without a set the default set is used

#### Scenario: A collection refuses another model

- **WHEN** a collection recorded for one embedding model is opened for another
- **THEN** opening it fails with an error naming both models, instead of mixing their vectors

The speed and accuracy of several models are compared with `evaluate-rag --embedding-models`
([retrieval-evaluation](../retrieval-evaluation/spec.md)).
