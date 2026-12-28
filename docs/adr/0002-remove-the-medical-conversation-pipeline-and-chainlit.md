# 0002. Remove the medical conversation pipeline, agent memory and the Chainlit app

Date: 2026-12-06
Status: **Accepted**, amended 2026-12-28 (#383). Removal in #342, part of #267 (owner decided on 2026-12-05 to remove
the pipeline and memory, and on 2026-12-06 to remove Chainlit too)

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

## Amendment (2026-12-28): a simple multi-turn medical chat

The removal stands. A simple multi-turn medical chat is wanted again. It is not the old pipeline restored: it is rebuilt
on `POST /api/v1/chat`, and each part is specified before it is built.

| Capability | Issue |
|---|---|
| Chat view in the React frontend, on `/api/v1/chat/stream` | #384 |
| Conversations stored per signed-in user, so that one can be resumed | #385 |
| Medical behaviour: answer from sources, say when unknown, refer urgent cases to a clinician | #386 |

Deliberately not coming back:

- **CrewAI agents:** one prompt over retrieved passages covers the wanted behaviour, with far fewer dependencies and
  something that can be tested with a fake model.
- **Chainlit:** React is the one user interface.
- **Long-term memory across conversations** (#387): see below.

### No long-term memory across conversations

The user story would be: *as a clinician, I want the assistant to recall what I discussed earlier, so that I do not
repeat context.* Resuming a stored conversation (#385) covers that need, and the user sees exactly what is recalled.

Memory that carries facts from one conversation into another is not built (#387, closed as not planned):

- It could surface one patient's details while another patient is discussed. No patient identity is verified here, so
  isolation cannot be enforced.
- Facts extracted by a model can be wrong, and the user would not see which ones shaped an answer.
- It adds retention, correction and erasure duties for personal health data.

If this is reconsidered, it must never remember: patient identifiers, another user's data, or anything from a deleted or
expired conversation.
