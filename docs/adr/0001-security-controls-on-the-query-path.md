# 0001. Security controls on the query path

Date: 2026-12-05
Status: **Accepted** by the owner on 2026-12-05, #306, part of #264

## Context

SR-007 and SR-011 ask for authenticated access, access control, audit and PII awareness. The parts exist as modules with
their own unit tests, but passing tests do not show that they are connected. Verified on `main` (paths relative to
`src/backend/`):

| Control | What is true today |
|---|---|
| Authentication on query routes | None. No route of `query_service` requires a token. `auth_service` runs separately. |
| Role-based access control | `QueryOrchestrator` accepts an `access_control` port and never reads it. `AccessControlAdapter` is imported by tests only. |
| Audit trail port | Same: stored, never read. `AuditTrailAdapter` is imported by tests only. |
| Request log | Active: `AuditLogMiddleware` logs method, path, status, latency and a digest of the bearer token (#345; it logged the first 8 characters before). It is a log line, not the audit trail. |
| Privacy sanitizer | Only `QueryOrchestrator.process_in_conversation` uses it, and nothing in `src/` calls that method. `api/ask.py` and `api/chat.py` build the orchestrator without any port. |
| Guardrails | `add_guardrails_middleware` has no caller. The Chainlit app imports `backend.rag_pipeline.guardrails`, which does not exist, and continues without it. |
| PII handling in medical agents | `medical_agents/base_agent.py` has its own PII checks for non-local models. It applies to the conversation pipeline only (see #267). |
| Memory access control | `memory` enforces its own role-based access. Not part of the query path (see #267). |
| Data sovereignty | Active: `DATA_SOVEREIGNTY_MODE=strict` makes the query service refuse to start with a cloud LLM backend. |

## Decision

Wire the controls that protect data on a default on-premises deployment, make them switchable, and remove what duplicates
them. Each line below is one follow-up Task with interface tests that fail when the control is disconnected.

| Control | Proposal | Default | Reason |
|---|---|---|---|
| Authentication on `/api/v1/*` (not health) | **wire**: validate the session token against `auth_service` | off, `AUTH_REQUIRED=true` to enable | SR-007 says "where configured"; the demo and the frontend keep working |
| Access control | **wire** behind authentication, using the user's roles | follows authentication | without an identity there is nothing to authorise |
| Audit trail | **wire** for question, retrieval and answer events, storing hashes rather than text | on | SR-011; no PII in the log |
| Privacy sanitizer | **wire** before any non-local LLM backend | on for cloud backends | the threat model of `privacy_guard` is the cloud provider; local models need no redaction |
| Guardrails middleware | **remove** the unused middleware; reconsider guardrails as an orchestrator port later | - | it parses HTTP bodies for routes it was never attached to, and pulls NeMo into the request path |
| Chainlit guardrails import | **remove** the dead import | - | the module does not exist |

## Alternatives

- **Remove all unwired controls.** Honest and cheap, but SR-007 and SR-011 would have to be withdrawn.
- **Wire everything on by default.** Strongest, but breaks the current demo, frontend and pre-push smoke test.

## Consequences

Until a follow-up is merged, documentation describes these controls as available modules, not as active protection. A
deployment must put authentication in front of the query service itself.
