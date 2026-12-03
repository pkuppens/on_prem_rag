"""RAG Inspector: compare retrieval strategies and inspect evidence over the production QA API (#206, #207).

A developer workbench: it only calls the existing backend, no RAG logic lives here.

Run against a locally running backend:

    uv run start-backend                               # FastAPI on http://localhost:8000
    uv run streamlit run streamlit_app/app.py

Point it at another backend (e.g. the docker-compose stack on port 9180) with:

    ON_PREM_RAG_API_URL=http://localhost:9180 uv run streamlit run streamlit_app/app.py
"""

from __future__ import annotations

import streamlit as st
from api_client import BackendError, clear_cache, get_api_url, query
from views import render_history_table, render_turn

STRATEGIES = ("dense", "sparse", "hybrid", "bm25")
# The backend default (0.7) drops relevant chunks for small embedding models (all-MiniLM scores ~0.6-0.7).
DEFAULT_SIMILARITY_THRESHOLD = 0.5
DEFAULT_TOP_K = 5


def sidebar_settings() -> dict:
    """Render the retrieval controls and return them as query arguments."""
    st.sidebar.header("Retrieval settings")
    strategy = st.sidebar.selectbox("Strategy", STRATEGIES)
    top_k = st.sidebar.slider("Top k chunks", 1, 20, DEFAULT_TOP_K)
    threshold = st.sidebar.slider("Similarity threshold", 0.0, 1.0, DEFAULT_SIMILARITY_THRESHOLD, 0.05)
    st.sidebar.caption(
        "Scores are normalised differently per strategy, so do not compare them across strategies; "
        "the threshold also cuts differently. In the backend, sparse and bm25 are the same retriever."
    )
    if st.sidebar.button("Clear cache", help="Use after ingesting or deleting documents."):
        clear_cache()
    return {"strategy": strategy, "top_k": top_k, "similarity_threshold": threshold}


def run_query(api_url: str, question: str, settings: dict) -> dict:
    """Return a history entry for one question under the given settings."""
    turn = {"question": question, **settings}
    try:
        with st.spinner("Retrieving and answering..."):
            result = query(api_url, question, **settings)
    except BackendError as e:
        return {**turn, "error": str(e)}
    return {
        **turn,
        "answer": result.get("answer", ""),
        "sources": result.get("sources", []),
        "average_similarity": result.get("average_similarity", 0.0),
        "seconds": result["seconds"],
        "cached": result["cached"],
    }


def main() -> None:
    """Streamlit entry point: retrieval controls, run history and a query input."""
    st.set_page_config(page_title="RAG Inspector", layout="wide")
    st.title("RAG Inspector")
    api_url = get_api_url()
    st.caption(f"Backend: {api_url}")
    settings = sidebar_settings()
    history: list[dict] = st.session_state.setdefault("history", [])

    question = st.chat_input("Ask a question about your documents...")
    if question:
        history.append(run_query(api_url, question, settings))
    # Chat input keeps no value after submit, so offer a re-run of the last question with changed settings.
    if history and st.button("Run last question with current settings"):
        history.append(run_query(api_url, history[-1]["question"], settings))

    for turn in history:
        render_turn(turn)
    render_history_table(history)


main()
