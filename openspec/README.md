# OpenSpec

Testable requirements for this repository. The SR/SSR rows in [docs/requirements/](../docs/requirements/) say *what* the
system must offer; the specs here say *how that is observed*, as scenarios a test can verify.

## Rules

- `specs/<capability>/spec.md` describes only behaviour that is true on `main` and has tests or a recorded reason why not.
- Wanted but unbuilt behaviour stays in `changes/` until the PR that implements it archives it.
- Capability names are kebab-case nouns, named after what a caller gets, not after a Python package.
- The `## Purpose` section of each spec links the SR/SSR IDs. Do not copy the requirement text.
- A test claims a scenario with `@pytest.mark.requirement("<capability>", "<scenario>")`; see
  [TEST_STRATEGY.md](../docs/testing/TEST_STRATEGY.md#requirement-traceability).
- A known bug is pinned with `xfail(strict=True)` and has an issue.

Validate (also run by CI):

```bash
npx -y @fission-ai/openspec@2.3.0 validate --specs --strict
```

## Capability list

A spec is added by the issue that owns the capability; a row without a link has no spec yet. The owning issue may split or
drop a row when it triages the code.

| Capability | SR / SSR | Owner |
|---|---|---|
| [health-readiness](specs/health-readiness/spec.md) | SR-008, SSR-API-002 | #272 (pilot) |
| [question-answering](specs/question-answering/spec.md) | SR-002, SR-004, SSR-QRY-001 | #265 |
| [retrieval](specs/retrieval/spec.md) | SR-003, SSR-VEC-001, SSR-QRY-002 | #265 |
| [document-ingestion](specs/document-ingestion/spec.md) | SR-001, SR-005, SSR-DOC-001 | #266 |
| [authentication](specs/authentication/spec.md) | SR-007, SSR-AUTH-001 | #264 |
| `access-control` | SR-011, SSR-SEC-001 | #264 |
| [user-administration](specs/user-administration/spec.md) | SR-011 | #371 |
| `audit-logging` | SR-011 | #264 |
| `privacy-protection` | SR-011 | #264 |
| `guardrails` | SR-011 | #264 |
| `agent-memory` | none yet | #267 |
| `medical-agents` | none yet | #267 |
| [speech-to-text](specs/speech-to-text/spec.md) | SR-004 | #268 |
| [progress-events](specs/progress-events/spec.md) | SR-001 | #268 |
| [llm-gateway](specs/llm-gateway/spec.md) | SR-006, SR-009, SSR-LLM-002 | #269 |
| [configuration](specs/configuration/spec.md) | SR-006, SSR-VEC-003 | #269 |
| [retrieval-evaluation](specs/retrieval-evaluation/spec.md) | SR-012, SSR-EVAL-001 | #269 |
