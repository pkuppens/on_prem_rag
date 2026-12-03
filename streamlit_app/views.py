"""Rendering of answers, retrieval evidence and the run history (#207)."""

from __future__ import annotations

import streamlit as st

NO_SOURCES_HINT = "No sources retrieved: the vector store may be empty, or lower the similarity threshold in the sidebar."


def _label(number: int, source: dict) -> str:
    return f"[{number}] {source.get('document_name', 'unknown document')} • page {source.get('page_number', '?')}"


def render_evidence(sources: list[dict]) -> None:
    """Show a score table for all sources, then one expander per source with its text preview."""
    if not sources:
        st.caption(NO_SOURCES_HINT)
        return
    st.dataframe(
        [
            {
                "#": i,
                "document": s.get("document_name"),
                "page": str(s.get("page_number", "?")),
                "score": s.get("similarity_score"),
            }
            for i, s in enumerate(sources, start=1)
        ],
        hide_index=True,
    )
    for i, source in enumerate(sources, start=1):
        with st.expander(_label(i, source)):
            st.text(source.get("text_preview", ""))


def render_turn(turn: dict) -> None:
    """Render one run: the question, the answer with its numbered sources, timing and evidence."""
    with st.chat_message("user"):
        st.write(turn["question"])
    with st.chat_message("assistant"):
        if "error" in turn:
            st.error(turn["error"])
            return
        st.write(turn["answer"])
        sources = turn["sources"]
        if sources:
            st.markdown("**Sources:** " + "; ".join(_label(i, s) for i, s in enumerate(sources, start=1)))
        st.caption(f"{turn['strategy']} • top k {turn['top_k']} • threshold {turn['similarity_threshold']:.2f}")
        label = "Round-trip time (cached result, original call)" if turn["cached"] else "Round-trip time"
        st.metric(label, f"{turn['seconds']:.2f} s", help="Retrieval plus LLM answer generation.")
        render_evidence(sources)


def render_history_table(history: list[dict]) -> None:
    """Compare the successful runs of this session side by side."""
    rows = [
        {
            "run": i,
            "question": t["question"],
            "strategy": t["strategy"],
            "top k": t["top_k"],
            "threshold": t["similarity_threshold"],
            "chunks": len(t["sources"]),
            "avg score": round(t["average_similarity"], 3),
            "seconds": round(t["seconds"], 2),
            "cached": t["cached"],
            "documents": ", ".join(dict.fromkeys(str(s.get("document_name")) for s in t["sources"])),
        }
        for i, t in enumerate((t for t in history if "error" not in t), start=1)
    ]
    if rows:
        st.subheader("Run history")
        st.dataframe(rows, hide_index=True)
