# Test Strategy

Created: 2025-02-20  
Updated: 2026-12-05

## Overview

This document defines the testing strategy for the on-premises RAG project: test pyramid policy, marker usage, and deduplication guidelines. It supports issue #118 (testing strategy redesign).

**Requirements traceability:** Automated tests primarily evidence **VAL-SR-*** rows in [requirements/REQUIREMENTS_TRACEABILITY_MATRIX.md](../requirements/REQUIREMENTS_TRACEABILITY_MATRIX.md). Per-change mini-matrices: [requirements-design-test-traceability.md](../technical/requirements-design-test-traceability.md).

## Test Levels

Pick the lowest level that can observe the behaviour. External and component interfaces come first for requirements; doctests
and unit tests are for internal logic with real branching.

| Level | Target | Real | Faked |
|---|---|---|---|
| Doctest / unit | pure internal logic | the function | I/O |
| Component contract | ports and adapters of a bounded context | the context, embedded stores in `tmp_path` | LLM, embedding model, network |
| External interface | HTTP / WebSocket / CLI | app, routing, middleware, validation | models, external services |
| End to end | main user flow | full stack | nothing (marked, outside the gate) |

Every test asserts observable behaviour; no execute-only tests. Mock only what is slow or external (model, network).

## Risk Tiers

Test depth follows the impact of failure.

| Risk tier | Areas | Coverage target | Scenarios |
|---|---|---|---|
| High | security and privacy, query, ingestion and persistence, memory isolation | >= 85% | every scenario tested, including negative ones |
| Medium | agents, speech and realtime, LLM gateway, configuration | >= 80% | every scenario tested or a recorded reason |
| Low | evaluation, data analysis, utilities | >= 70%, or removed | main behaviour |

The targets are goals (#261); the enforced floors are in `coverage_floors.toml`. For high-risk requirements, show once that
the test fails when the behaviour is broken. Pin a known bug with `xfail(strict=True, reason="BUG: #NNN")`.

## Requirement Traceability

Requirements are the SR/SSR rows in [docs/requirements/](../requirements/); [openspec/specs/](../../openspec/README.md)
describes them as testable scenarios and links the IDs. A test names the scenario it verifies:

```python
@pytest.mark.requirement("health-readiness", "Root liveness")
def test_root_liveness(): ...
```

The first argument is the spec folder, the second the text after `#### Scenario:`. The marker also works on a class or in
`pytestmark`. Run all tests of the marked kind with `uv run pytest -m requirement`.

```bash
uv run python scripts/requirement_trace.py   # scenarios per capability, and those without tests
```

The report is added to the CI unit job summary. A scenario without a test is listed there. A marker that matches no
scenario fails the report and the unit tests, so renaming a scenario means updating its tests.

## Doctests

Small internal logic can be tested next to the code. Only the modules listed in `DOCTEST_MODULES` in
[tests/test_doctests.py](../../tests/test_doctests.py) are run; they run in the CI unit job like any other test.

To add a module:

1. Check that it is pure: its examples need no service, model, network or file system.
2. Add `>>>` examples to the docstrings, showing behaviour a reader should know, including an edge case.
3. Add the dotted module name to `DOCTEST_MODULES`.
4. Run `uv run pytest tests/test_doctests.py`.

A listed module without doctests fails the test, so removing the examples means removing the entry.

## Test Pyramid Policy

### Layers

| Layer | Purpose | Example | Markers |
|-------|---------|---------|---------|
| **Unit** | Test logic in isolation; fast; no external services | `chunk_documents()`, `DocumentLoader.load_document()` with small files | Default (no slow/internet) |
| **Integration** | Test wiring between components; may use real models/network | PDF → chunk → embed → store pipeline | `slow`, `internet` |
| **E2E** | Full stack; Docker, real services | Backend + auth + frontend | `docker` |

### Rule: No Duplicate Assertions

- **Unit tests** cover business logic (e.g. chunking algorithm, duplicate detection logic).
- **Integration tests** cover wiring (e.g. pipeline from PDF to vector store).
- **Never** assert the same behavior in both: if a unit test validates `chunk_documents` output, integration tests should not re-assert that same contract—they assert end-to-end results.

### Rule: Unit Tests Use Light Data

- Prefer synthetic or small fixture data for unit tests.
- Avoid loading full 144-page PDFs in unit tests; use smaller files or mocks.
- If a test needs a real PDF, use the smallest available (e.g. 2005.11401v4.pdf) and consider `@pytest.mark.slow`.

## Marker Policy

### Execution Context

- **Default**: Unit tests (no marker). Run in CI fast path.
- **slow**: >5s or model loading. Run in performance job.
- **internet**: Requires network. Run in integration job.
- **ollama**, **docker**, **cloud_llm**: Specialized resources. Run manually or in dedicated jobs.

### CI Behaviour

- **guardrails_ci_skip**: PyTorch CPU compatibility on some GitHub runners.
- **ci_skip**: Missing models or runner resources.
- **ci_setup**: CI configuration validation.

### New Test Requirement

Every new test must have at least one category marker (`unit` implied by default, or `slow`, `internet`, etc.) so CI can select the right subset.

## Deduplication Audit (2025-02-20)

### Findings

1. **DocumentLoader (duplicate coverage)**  
   - `tests/core/test_document_loader.py`: Unit tests with small text/md/html files; `test_duplicate_detection` uses a temp text file.  
   - `tests/test_document_loader.py`: PDF-focused tests; `test_duplicate_detection` and `test_metadata_consistency` use the full 144-page PDF (2303.18223v16.pdf), causing ~6s each.  
   - **Recommendation**: Use smaller PDF (2005.11401v4.pdf) for duplicate/consistency tests in `test_document_loader.py`, or move PDF-heavy tests to integration. Reduces unit job time without losing coverage.

2. **Chunking vs integration**  
   - `tests/test_chunking.py`: Pure `chunk_documents()` with `Document` objects.  
   - `tests/test_pdf_embedding_integration.py`: Full pipeline; chunking exercised via `chunk_pdf()`.  
   - **Status**: Compliant. Unit tests logic; integration tests wiring.

3. **Embeddings**  
   - `tests/test_embeddings.py`: Mix of mocked (fast) and real-model (slow+internet) tests.  
   - **Status**: Good separation; mocked tests in default unit run.

### No Redundant Removals

No tests were removed in this audit. Recommendations are for optimisation (Task 3) and consolidation where appropriate.

## Fixture Scope Policy

- **session**: Immutable resources (e.g. config, read-only fixtures).
- **module**: Per-file DB or model; reset between files.
- **function**: Mutable state; default when unsure.

## Coverage Scope

- **In scope**: `src/backend` and `streamlit_app` (line and branch coverage), as listed under `[tool.coverage.run]` in `pyproject.toml`.
- **Out of scope**: Notebooks, scripts, tooling, the React frontend.
- **CI gate**: the unit test job runs with `--cov-fail-under=70` (line + branch, as measured by `coverage.py`) and fails below it. Baseline with the Streamlit app included (#291): 77.3% (line-only: 80.5%). Raise the floor as the baseline rises; do not lower it (see the `test-coverage` skill).
- **Per-area floors**: `coverage_floors.toml` holds a floor per package (and for the weakest files in priority packages such as `medical_agents`). The unit job fails if any area drops below its own floor, so a weak area cannot hide behind a strong total. Floors only go up: the check prints `raise floor to N` when an area has improved, and the bump belongs in the same PR. Lowering one needs owner approval and a linked recovery issue. Check locally with `python .claude/skills/test-coverage/coverage_tool.py floors` after a `run`.
- **CI target**: 80% line coverage. Below it the job emits a GitHub warning annotation but does not fail.
- **Accepted gap**: the gate only measures the unit job, which deselects `slow`, `ollama`, `docker`, `internet` and `ci_skip` tests. Code only exercised by those tests counts as uncovered, and we accept a 70% floor because of this. Mocking or stubbing those paths so they count toward the unit number is preferred but not required.
- **HTML report**: `htmlcov/` in the `coverage-reports` artifact. See [CI_SETUP.md#coverage-reports](../technical/CI_SETUP.md#coverage-reports) for download instructions.
- **Per-component report (informational)**: the unit job summary and one sticky PR comment (updated in place) show the total (line + branch, the number the gate decides on) plus a per-component table with coverage, statements, missed lines and floor. Generated by `coverage_tool.py report`; it never fails the job. Detail per file: `htmlcov/` in the artifact.

### Downloading coverage (gh CLI)

If the Artifacts section is not visible on the run page, use:

```bash
gh run download <RUN_ID> --name coverage-reports --dir tmp/coverage-reports
```

Then open `tmp/coverage-reports/htmlcov/index.html` for the per-file report.

## CI Pipeline

- **Fast path**: setup → lint + model-download (parallel) → test-unit. Target: <3 min for unit job.
- **Full path**: + test-performance (10 min timeout), test-integration (15 min timeout). Target: <8 min total on PR.
- **Job timeouts**: unit 5 min, performance 10 min, integration 15 min.

## Environment Matrix

| Environment | Workers | Notes |
|-------------|---------|------|
| **CI (GitHub Actions)** | `-n auto` | 2 physical cores on public runners; use `--dist loadfile` |
| **Local** | `-n 4` or `min(4, cpu_count-2)` | Cap to avoid overload; document in AGENTS.md |

## References

- [TEST_TIMINGS_BASELINE.md](TEST_TIMINGS_BASELINE.md) — Baseline slow test durations
- [.github/workflows/python-ci.yml](../../.github/workflows/python-ci.yml) — CI test jobs
- [docs/technical/CI_TROUBLESHOOTING.md](../technical/CI_TROUBLESHOOTING.md) — CI issues and workarounds
