# retrieval Specification

## Purpose

Finding the stored chunks that answer a query, by meaning, by words or both. Implements SR-003, SSR-VEC-001 and
SSR-QRY-002 ([system requirements](../../../docs/requirements/SYSTEM_REQUIREMENTS.md#sr-003--retrieval-modes)).

## Requirements

### Requirement: Results identify their source

Every strategy SHALL return chunks best first, each with its text, document name, page, record id and a similarity score.

#### Scenario: Source reference

- **WHEN** chunks are retrieved with any strategy
- **THEN** each result names the document and page it was stored with
- **AND** the score of a result belongs to its own text

#### Scenario: Empty store

- **WHEN** nothing is stored
- **THEN** every strategy returns no results

### Requirement: Retrieval by meaning

The system SHALL rank chunks by the similarity of their embeddings with strategy `dense`.

#### Scenario: Dense ranking

- **WHEN** the strategy is `dense`
- **THEN** chunks are ranked by similarity of their embedding to the embedding of the query

#### Scenario: Unknown strategy

- **WHEN** the strategy is not recognised
- **THEN** dense retrieval is used

### Requirement: Retrieval by words

With strategy `sparse` or `bm25` the system SHALL rank chunks by BM25 over their words.

#### Scenario: Exact term

- **WHEN** a query holds a term, such as a code or drug name, found in one chunk
- **THEN** that chunk ranks first with score 1.0
- **AND** chunks sharing no word with the query are not returned

#### Scenario: Only match

- **WHEN** exactly one stored chunk shares a word with the query
- **THEN** it is returned even with a similarity threshold

#### Scenario: Accented words

- **WHEN** a query holds a word with accented letters
- **THEN** it matches that word as a whole

### Requirement: Combined retrieval

The system SHALL combine both kinds of ranking with strategy `hybrid`.

#### Scenario: Hybrid ranking

- **WHEN** the strategy is `hybrid`
- **THEN** the dense and sparse rankings are merged, and a chunk ranked by both comes before chunks ranked by one

### Requirement: Re-ranking

Retrieved candidates SHALL be re-ordered when re-ranking or diversity is switched on.

#### Scenario: Cross-encoder

- **WHEN** re-ranking is on
- **THEN** more candidates than requested are fetched, ordered by the cross-encoder, and the best `top_k` are returned

#### Scenario: Equally relevant candidates

- **WHEN** the cross-encoder scores all candidates the same, or there is one
- **THEN** they keep score 1.0

#### Scenario: Diversity

- **WHEN** maximal marginal relevance is on and two candidates say the same
- **THEN** a different chunk, also from beyond the first `top_k`, is preferred over the repetition

### Requirement: Result limits

The system SHALL respect the number of results and the minimum score asked for.

#### Scenario: Limit and threshold

- **WHEN** `top_k` and a similarity threshold are given
- **THEN** at most `top_k` results are returned, none scoring below the threshold

### Requirement: Search without an answer

`POST /api/v1/retrieval/chunks` SHALL return the chunks nearest in meaning to a query, without calling a language model.

#### Scenario: Chunk search

- **WHEN** a client posts a query
- **THEN** the response lists up to `top_k` chunks best first, each with its own text, source and score, and the best text

#### Scenario: Chunk search without a query

- **WHEN** the query is missing or empty
- **THEN** the request is rejected and the store is not searched
