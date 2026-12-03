"""Tests for the Streamlit RAG Inspector (streamlit_app/, #206, #207).

The app is run headlessly with Streamlit's AppTest; httpx.post is patched so no backend is needed.
Mocked responses are built with the backend's own AnswerFormatter, so their shape follows the API.
The V-numbers refer to the validation criteria in issue #207.
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
import streamlit
from fastapi import FastAPI
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from backend.query_service.api import ask
from backend.query_service.application.answer_formatter import AnswerFormatter
from backend.query_service.application.query_orchestrator import QueryOrchestrator
from backend.retrieval.application.search_service import create_retrieval_service

APP_DIR = Path(__file__).resolve().parent.parent / "streamlit_app"
APP_PATH = str(APP_DIR / "app.py")
sys.path.insert(0, str(APP_DIR))  # `streamlit run` does this for the app's sibling modules


def _chunk(name: str, text: str, score: float) -> dict:
    return {"record_id": name, "document_name": name, "page_number": 3, "similarity_score": score, "text": text}


CHUNKS = [_chunk("guideline.pdf", "Start metformin...", 0.912), _chunk("leaflet.pdf", "Check renal function.", 0.7)]
QA_RESPONSE = AnswerFormatter().format_answer("Metformin is the first-line treatment.", CHUNKS).to_dict()


@pytest.fixture(autouse=True)
def _empty_cache():
    streamlit.cache_data.clear()


def _ok_post(payload: dict = QA_RESPONSE) -> MagicMock:
    response = MagicMock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return MagicMock(return_value=response)


def _start() -> AppTest:
    return AppTest.from_file(APP_PATH, default_timeout=30).run()


def _run_with_question(question: str, post: MagicMock) -> AppTest:
    with patch("httpx.post", post):
        at = _start()
        at.chat_input[0].set_value(question).run()
    return at


def _rerun_last(at: AppTest) -> None:
    next(b for b in at.button if b.label.startswith("Run last question")).click().run()


def test_controls_are_sent_as_a_valid_ask_request():
    """V1: As an evaluator I want to pick strategy, top_k and threshold, so I control retrieval."""
    post = _ok_post()
    with patch("httpx.post", post):
        at = _start()
        at.sidebar.selectbox[0].set_value("hybrid")
        at.sidebar.slider[0].set_value(8)
        at.sidebar.slider[1].set_value(0.25)
        at.chat_input[0].set_value("What is the first-line treatment?").run()

    assert not at.exception
    assert post.call_args.args[0] == "http://localhost:8000/api/v1/qa"
    sent = post.call_args.kwargs["json"]
    assert sent == {"question": "What is the first-line treatment?", "strategy": "hybrid", "top_k": 8, "similarity_threshold": 0.25}
    assert ask.AskRequest(**sent).strategy == "hybrid"


def test_controls_match_api_contract():
    """V2: Ensure the UI offers exactly the strategies and ranges the API accepts."""
    at = _start()
    schema = ask.AskRequest.model_json_schema()["properties"]

    assert tuple(at.sidebar.selectbox[0].options) == ask.VALID_STRATEGIES
    for slider, field in zip(at.sidebar.slider, ("top_k", "similarity_threshold"), strict=True):
        assert (slider.min, slider.max) == (schema[field]["minimum"], schema[field]["maximum"])


def test_answer_evidence_scores_and_time_are_shown():
    """V3: As an evaluator I want the answer tied to numbered evidence with scores and timing."""
    at = _run_with_question("What is the first-line treatment?", _ok_post())

    assert not at.exception
    rendered = [m.value for m in at.markdown]
    assert QA_RESPONSE["answer"] in rendered
    assert "**Sources:** [1] guideline.pdf • page 3; [2] leaflet.pdf • page 3" in rendered
    assert [e.label for e in at.expander] == ["[1] guideline.pdf • page 3", "[2] leaflet.pdf • page 3"]
    assert [e.text[0].value for e in at.expander] == ["Start metformin...", "Check renal function."]
    evidence, history = (d.value for d in at.dataframe)
    assert list(evidence["score"]) == [0.912, 0.7]
    assert history["documents"][0] == "guideline.pdf, leaflet.pdf"
    assert at.metric[0].label == "Round-trip time"
    assert at.metric[0].value.endswith(" s")


def test_identical_query_is_cached_until_settings_change_or_cache_is_cleared():
    """V4: As an evaluator I want repeat queries served from cache, and changed settings to query again."""
    post = _ok_post()
    with patch("httpx.post", post):
        at = _start()
        at.chat_input[0].set_value("q").run()
        at.chat_input[0].set_value("q").run()
        assert post.call_count == 1
        assert "cached" in at.metric[1].label

        at.sidebar.selectbox[0].set_value("bm25").run()
        _rerun_last(at)
        assert post.call_count == 2

        at.sidebar.slider[0].set_value(3).run()
        _rerun_last(at)
        assert post.call_count == 3

        next(b for b in at.sidebar.button if b.label == "Clear cache").click().run()
        _rerun_last(at)
        assert post.call_count == 4

    history = at.dataframe[-1].value
    assert list(history["strategy"]) == ["dense", "dense", "bm25", "bm25", "bm25"]
    assert list(history["cached"]) == [False, True, False, False, False]


def test_errors_are_not_cached():
    """V4: As a developer I want a failed query retried, so a restarted backend is picked up."""
    post = MagicMock(side_effect=httpx.ConnectError("connection refused"))
    with patch("httpx.post", post):
        at = _start()
        at.chat_input[0].set_value("q").run()
        at.chat_input[0].set_value("q").run()

    assert post.call_count == 2


CORPUS = [
    ("diet.txt", "Dietary advice for adults: vegetables and water.", [1.0, 0.0]),
    ("exercise.txt", "Walking daily improves condition.", [0.9, 0.4]),
    ("metformin.txt", "Metformin contraindicated in renal failure.", [0.0, 1.0]),
    ("sleep.txt", "Sleep hygiene and screen time.", [0.5, 0.8]),
]


class FakeStore:
    """Dense ranking follows the vectors (query [1, 0]); BM25 ranks on the real text."""

    def search(self, query_embedding: list[float], top_k: int) -> list[dict]:
        scored = [_chunk(n, t, sum(a * b for a, b in zip(query_embedding, v, strict=True))) for n, t, v in CORPUS]
        return sorted(scored, key=lambda c: -c["similarity_score"])[:top_k]

    def get_all_chunks(self, limit: int = 100_000) -> tuple[list[str], list[str], list[dict]]:
        return [n for n, _, _ in CORPUS], [t for _, t, _ in CORPUS], [{"document_name": n} for n, _, _ in CORPUS]


class FakeRetrieval:
    def retrieve(self, query: str, top_k: int = 5, similarity_threshold: float = 0.0, strategy: str | None = None) -> list[dict]:
        embedder = MagicMock()
        embedder.get_text_embedding.return_value = [1.0, 0.0]
        service = create_retrieval_service(strategy=strategy, embedding_provider=embedder, vector_store=FakeStore())
        return service.retrieve(query, top_k=top_k, similarity_threshold=similarity_threshold)


def test_strategies_give_different_evidence_through_the_real_api(monkeypatch: pytest.MonkeyPatch):
    """V5: As an evaluator I want dense, sparse and hybrid runs to show their own evidence.

    UI -> real /api/v1/qa route -> real orchestrator and retrieval code; embeddings, store and LLM are fakes.
    """
    llm = MagicMock()
    llm.generate.return_value = "answer"
    monkeypatch.setattr(ask, "orchestrator", QueryOrchestrator(retrieval_service=FakeRetrieval(), completion_service=llm))
    api = FastAPI()
    api.include_router(ask.router)
    client = TestClient(api)

    def post(url: str, json: dict, timeout: float) -> httpx.Response:
        return client.post(url, json=json)

    with patch("httpx.post", post):
        at = _start()
        at.sidebar.slider[1].set_value(0.0)
        at.chat_input[0].set_value("metformin renal contraindicated").run()
        for strategy in ("sparse", "hybrid"):
            at.sidebar.selectbox[0].set_value(strategy).run()
            _rerun_last(at)

    assert not at.exception
    assert not at.error
    documents = list(at.dataframe[-1].value["documents"])
    assert documents[0].startswith("diet.txt")
    assert documents[1].startswith("metformin.txt")
    assert len(set(documents)) == 3


@pytest.mark.parametrize("module", ["app.py", "api_client.py", "views.py"])
def test_modules_stay_small(module: str):
    """V6: Ensure the workbench stays a thin UI: each module at most 150 lines."""
    assert len((APP_DIR / module).read_text(encoding="utf-8").splitlines()) <= 150


def test_conversation_keeps_previous_turns():
    """As a developer I want earlier questions to stay visible, so runs can be compared in order."""
    with patch("httpx.post", _ok_post()):
        at = _start()
        at.chat_input[0].set_value("first question").run()
        at.chat_input[0].set_value("second question").run()

    rendered = [m.value for m in at.markdown]
    assert rendered.index("first question") < rendered.index("second question")
    assert len(at.session_state["history"]) == 2


def test_unreachable_backend_shows_error():
    """As a developer I want a visible error with start instructions when the backend is down."""
    at = _run_with_question("anything", MagicMock(side_effect=httpx.ConnectError("connection refused")))

    assert not at.exception
    assert len(at.error) == 1
    assert "Could not reach backend" in at.error[0].value
    assert "uv run start-backend" in at.error[0].value


def test_timeout_shows_ollama_hint():
    """As a developer I want a timeout explained (slow or stopped LLM), not reported as unreachable."""
    at = _run_with_question("anything", MagicMock(side_effect=httpx.ReadTimeout("timed out")))

    assert not at.exception
    assert "did not answer within" in at.error[0].value
    assert "Ollama" in at.error[0].value


@pytest.mark.parametrize(
    ("response_args", "expected"),
    [
        ({"text": "LLM unavailable"}, ["503", "LLM unavailable"]),
        (
            {"json": {"detail": {"error": "LLM model not available", "remediation": ["Pull the model: ollama pull mistral"]}}},
            ["LLM model not available", "ollama pull mistral"],
        ),
    ],
)
def test_backend_http_errors_are_explained(response_args: dict, expected: list[str]):
    """As a developer I want backend errors shown with status code and remediation steps."""
    request = httpx.Request("POST", "http://localhost:8000/api/v1/qa")
    response = httpx.Response(503, request=request, **response_args)

    at = _run_with_question("anything", MagicMock(return_value=response))

    assert not at.exception
    for fragment in expected:
        assert fragment in at.error[0].value


def test_api_url_from_env(monkeypatch: pytest.MonkeyPatch):
    """Ensure ON_PREM_RAG_API_URL overrides the default backend URL (trailing slash stripped)."""
    monkeypatch.setenv("ON_PREM_RAG_API_URL", "http://localhost:9180/")
    post = _ok_post()
    _run_with_question("q", post)

    assert post.call_args.args[0] == "http://localhost:9180/api/v1/qa"


def test_empty_sources_shows_hint():
    """Ensure an answer without sources tells the user the vector store may be empty."""
    at = _run_with_question("q", _ok_post({**QA_RESPONSE, "sources": []}))

    assert len(at.expander) == 0
    assert any("No sources retrieved" in c.value for c in at.caption)
