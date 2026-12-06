# 0002. Remove the medical conversation pipeline, agent memory and the Chainlit app

Date: 2026-12-06
Status: **Proposed**, #342, part of #267 (owner decided on 2026-12-05 to remove the pipeline and memory, and on 2026-12-06 to remove Chainlit too)

## Context

The demo of this project is: upload a PDF, ask a question, get a cited answer, optionally by voice. The React frontend
does exactly that through the question-answering service. Three other things were never part of that path:

- a medical conversation pipeline (CrewAI agents and tasks, `POST /api/v1/retrieval/conversations`),
- an agent memory (`backend/memory`),
- a Chainlit chat app that only the pipeline used.

None was verified end to end, none was used by the React frontend, and they pulled in `crewai` and `chainlit`.

## Decision

Remove them, with their tests, coverage floors and the dependencies nothing else uses.

Removed: `backend/medical_agents`, `backend/memory`, `rag_pipeline/agents`, `rag_pipeline/tasks`, `rag_pipeline/main.py`,
`rag_pipeline/core/rag_system.py` (`LocalRAGSystem`), the `/conversations` route, `src/frontend/chat`, the `start-chat`
script, the guardrails audit action's memory write, and the dependencies `crewai`, `crewai-tools` and `chainlit`.

## Consequences

- One user interface (React) plus the Streamlit inspector; the UI smoke test drops the Chainlit steps.
- Medical-domain features (extraction, summaries, language assessment) are gone. They stay in git history if wanted again.
- Older design documents (DDD plans, API redesign, WBSO reports) still mention the removed modules. They describe the
  history and were not rewritten.
