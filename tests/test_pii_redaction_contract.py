"""Contract tests: personal data is redacted from prompts before a cloud language model sees them.

Scenarios of openspec/specs/privacy-redaction/spec.md (ADR 0001). Real routes, orchestrator, prompt builder and
sanitizer; retrieval and the language model are replaced.
"""

from itertools import count
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.llm_gateway.infrastructure.config import CLOUD_BACKENDS
from backend.query_service.api import ask, chat
from backend.query_service.api.app import app

PII = ["mevrouw Jansen", "jan@example.nl", "123456789"]
QUESTION = f"What does {PII[0]} take?"
PASSAGE = f"Contact {PII[1]}, BSN {PII[2]}, ibuprofen twice a day."
EARLIER = f"Her mail is {PII[1]}"
CHUNK = {"text": PASSAGE, "document_name": "file.pdf", "page_number": 1, "similarity_score": 0.9}
HISTORY = [{"role": "user", "content": EARLIER}, {"role": "assistant", "content": "ok"}, {"role": "user", "content": QUESTION}]
ROUTES = [
    ("/api/v1/qa", {"question": QUESTION}),
    ("/api/v1/chat", {"messages": HISTORY}),
    ("/api/v1/chat/stream", {"messages": HISTORY}),
    ("/api/v1/chat/stream", {"messages": HISTORY, "direct": True}),
]
_clients = count()


@pytest.fixture
def prompts(monkeypatch):
    """Ask over a route and return the prompts the language model received."""
    monkeypatch.delenv("PII_REDACTION_ENABLED", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    received: list[str] = []
    retrieval, llm = MagicMock(), MagicMock()
    retrieval.retrieve.return_value = [dict(CHUNK)]
    llm.generate.side_effect = lambda prompt: received.append(prompt) or "answer"
    llm.generate_stream.side_effect = lambda prompt: received.append(prompt) or iter(["answer"])

    def ask_over(backend: str, path: str, body: dict) -> str:
        monkeypatch.setenv("LLM_BACKEND", backend)
        response = TestClient(app, client=(f"pii-{next(_clients)}", 50000)).post(path, json=body)
        assert response.status_code == 200 and received
        return "\n".join(received)

    patches = [
        patch.object(route.orchestrator, name, fake)
        for route in (ask, chat)
        for name, fake in (("_retrieval", retrieval), ("_llm", llm))
    ]
    for active in patches:
        active.start()
    yield ask_over
    for active in patches:
        active.stop()


@pytest.mark.requirement("privacy-redaction", "Cloud model")
@pytest.mark.parametrize("backend", sorted(CLOUD_BACKENDS))
@pytest.mark.parametrize(("path", "body"), ROUTES)
def test_cloud_model_receives_no_detected_pii(prompts, backend, path, body):
    sent = prompts(backend, path, body)

    assert not [value for value in PII if value in sent]
    assert "[PERSOON]" in sent


@pytest.mark.requirement("privacy-redaction", "Local model")
@pytest.mark.parametrize(("path", "body"), ROUTES)
def test_local_model_receives_the_text(prompts, path, body):
    assert PII[0] in prompts("ollama", path, body)


@pytest.mark.requirement("privacy-redaction", "Switched off")
def test_switched_off(prompts, monkeypatch):
    monkeypatch.setenv("PII_REDACTION_ENABLED", "false")

    assert PII[2] in prompts("openai", *ROUTES[0])
