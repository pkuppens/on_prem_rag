# retrieval-evaluation Specification

## Purpose

Measuring how well retrieval strategies find known passages, with the `evaluate-rag` command. Implements SR-012 and
SSR-EVAL-001 ([system requirements](../../../docs/requirements/SYSTEM_REQUIREMENTS.md#sr-012--retrieval-quality-evaluation)).

## Requirements

### Requirement: Metrics per strategy

`evaluate-rag` SHALL run every question of a benchmark file with each requested strategy over the configured vector store
and SHALL report precision, recall, mean reciprocal rank and hit rate per strategy.

#### Scenario: Benchmark run

- **WHEN** a benchmark is evaluated against a store holding the expected passages
- **THEN** the report lists per strategy the metrics of each question and their averages

#### Scenario: Report files

- **WHEN** an output path is given
- **THEN** the full report is written as JSON and a comparison table as Markdown

#### Scenario: Run history

- **WHEN** a run finishes
- **THEN** one line per strategy is appended to the history file, unless history is switched off

#### Scenario: Short passages

- **WHEN** an expected passage is too short to be matched
- **THEN** it does not count as found

#### Scenario: Missing benchmark

- **WHEN** the benchmark file does not exist
- **THEN** the command fails with a message naming it

### Requirement: Comparing embedding models

`evaluate-rag` SHALL compare several embedding models on one corpus and benchmark, without changing the configured
vector store.

#### Scenario: Comparison

- **WHEN** several embedding models and a corpus folder are given
- **THEN** the report, the table and the history list the metrics per model and strategy, with the time to index the
  corpus and the mean time per query next to the accuracy, so the cost of a faster model can be read off

#### Scenario: Empty corpus

- **WHEN** the corpus folder holds no documents
- **THEN** the command fails with a message naming it
