# Triage of unused and test-only modules

Created: 2026-12-05
Updated: 2026-12-05

Decisions for the candidates of #263: coverage is not a reason to keep code. Paths are relative to `src/backend/`.

**Method:** every import in tracked `*.py` files was resolved with `ast` (including relative imports and dotted names in
string literals such as `patch()` targets), and tracked notebooks, `*.toml`, `*.yml`, Dockerfiles and shell scripts were
searched for the dotted and slashed names. "Tests only" means that the sole importers are tests.

The DDD documents (`DDD_TARGET_ARCHITECTURE.md`, `DDD_EXTRACTION_PLAN.md`) describe a design and its migration. They may
name modules that this triage removes; they are not evidence of use.

## Modules

| Module | Importers | Decision | Issue |
|---|---|---|---|
| `query_service/infrastructure/websocket.py` | none; progress WebSockets are served by `query_service/api/websocket.py` | delete | #298 |
| `rag_pipeline/config/parameter_exploration.py` | none | delete | #298 |
| `ingestion/domain/interfaces.py` | none; nothing implements the `IDocumentLoader`, `IChunker` or `IEmbeddingGenerator` ports | delete | #298 |
| `ingestion/domain/aggregates.py`, `events.py` | tests only; no ingestion flow creates a job or emits these events | delete | #299 |
| `security/security_manager.py` | tests only; `auth_service` has its own token and password handling | delete | #299 |
| `session_detection.py` | tests only; the WBSO pipeline (`src/wbso/`) does not use it | delete | #299 |
| `guardrails/middleware.py` | tests only | decide with the other security controls | #264 |
| `query_service/adapters/{access_control,audit,privacy_guard}.py` | tests only | decide with the other security controls | #264 |

## Compatibility shims

| Shim | Importers | Decision | Issue |
|---|---|---|---|
| `rag_pipeline/api/*` | `start-backend`, Dockerfile, compose, k8s | keep | - |
| `rag_pipeline/core/{bm25_store,db_query,qa_system}.py` | none (`db_query` is an unused NL2SQL placeholder, not a shim) | delete | #300 |
| `rag_pipeline/core/metadata_store.py` | tests only | delete; test imports `ingestion/infrastructure/metadata_store.py` | #300 |
| `rag_pipeline/evaluation/*` | none; `evaluate-rag` runs `backend.evaluation.cli` | delete | #300 |
| `rag_pipeline/utils/progress_notifier.py` | none | delete | #300 |
| `memory/{access_control,entity_store,session_store,vector_memory}.py` | tests only | delete; tests import the canonical modules | #300 |

## privacy_guard (#400, 2026-12-28)

Deleted, because nothing in production called them: `Transformation`, `AnonymizedText`, `CloudEligibility`,
`PIIDetection`, `get_pii_type`, `age_to_decade`, `postal_code_to_region`, the `PIICategory` helper properties and
`privacy_guard/infrastructure/llm_prompts.py`. The prompt templates for local-model PII detection stay in git history; a
local-model check for better recall would be a new decision (#264).
