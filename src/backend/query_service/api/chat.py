"""Conversational chat API endpoint for the Query Service.

Same URL paths as the original rag_pipeline/api/chat.py for backward compatibility.
Implements POST /api/v1/chat with message history and SSE streaming.
"""

import json
from collections.abc import Callable, Generator, Iterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.query_service.adapters.audit import AuditTrailAdapter
from backend.query_service.adapters.privacy_guard import redact_for_cloud
from backend.query_service.application.query_orchestrator import QueryOrchestrator, new_query_id
from backend.rag_pipeline.config.llm_config import get_llm_config
from backend.rag_pipeline.core.llm_providers import ModelNotFoundError
from backend.rag_pipeline.utils.logging import StructuredLogger

from .errors import model_unavailable_detail
from .exception_handlers import INTERNAL_ERROR
from .metrics import get_metrics
from .permissions import MAY_ASK

logger = StructuredLogger(__name__)
router = APIRouter(prefix="/api/v1/chat", tags=["chat"])

orchestrator = QueryOrchestrator(audit_trail=AuditTrailAdapter(), prompt_filter=redact_for_cloud)


class ChatMessage(BaseModel):
    """Single message in a conversation."""

    role: str = Field(..., description="Role: 'user' or 'assistant'")
    content: str = Field(..., description="Message content")


class ChatRequest(BaseModel):
    """Request payload for the chat endpoint."""

    messages: list[ChatMessage] = Field(
        ...,
        min_length=1,
        description="Conversation history. Last message should be from user.",
    )
    top_k: int = Field(default=5, ge=1, le=20, description="Number of chunks to retrieve")
    similarity_threshold: float = Field(default=0.7, ge=0.0, le=1.0, description="Minimum similarity score")
    direct: bool = Field(
        default=False,
        description="When True (stream only), skip RAG retrieval and stream LLM response directly.",
    )


def _sources(chunks: list[dict]) -> list[dict]:
    """Source references of the retrieved chunks, with a preview of at most 200 characters."""
    return [
        {
            "document_name": c["document_name"],
            "page_number": c.get("page_number", "unknown"),
            "similarity_score": c["similarity_score"],
            "text_preview": (c["text"][:200] + "...") if len(c["text"]) > 200 else c["text"],
        }
        for c in chunks
    ]


def _format_sse(data: dict) -> str:
    """Format dict as SSE data line."""
    return f"data: {json.dumps(data)}\n\n"


class ChatResponse(BaseModel):
    """Response payload for the chat endpoint."""

    answer: str
    sources: list[dict]
    confidence: str
    chunks_retrieved: int
    average_similarity: float


@router.post("", response_model=ChatResponse, dependencies=MAY_ASK)
async def chat(payload: ChatRequest) -> ChatResponse:
    """Conversational RAG: answer with message history context."""
    if not payload.messages:
        raise HTTPException(status_code=400, detail="At least one message is required")

    last_msg = payload.messages[-1]
    if last_msg.role != "user":
        raise HTTPException(status_code=400, detail="Last message must be from user")

    question = last_msg.content.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Last message content must not be empty")

    try:
        get_metrics().record_query()
        llm_config = get_llm_config()
        logger.info("Chat query", question=question, llm_backend=llm_config.backend_model_pair)

        history = [{"role": m.role, "content": m.content} for m in payload.messages[:-1]]

        query_id = new_query_id()
        chunks = orchestrator.retrieve_relevant_chunks(
            question,
            top_k=payload.top_k,
            similarity_threshold=payload.similarity_threshold,
            query_id=query_id,
        )

        if not chunks:
            return ChatResponse(
                answer="I couldn't find relevant information to answer your question.",
                sources=[],
                confidence="low",
                chunks_retrieved=0,
                average_similarity=0.0,
            )

        answer = orchestrator.generate_answer(
            question, chunks, conversation_history=history if history else None, query_id=query_id
        )

        avg_sim = sum(c["similarity_score"] for c in chunks) / len(chunks)
        confidence = "high" if avg_sim > 0.8 else "medium" if avg_sim > 0.6 else "low"

        return ChatResponse(
            answer=answer.strip(),
            sources=_sources(chunks),
            confidence=confidence,
            chunks_retrieved=len(chunks),
            average_similarity=avg_sim,
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except ModelNotFoundError as e:
        logger.warning("LLM model not available", model=e.model_name, host=e.host, error=str(e))
        raise HTTPException(status_code=503, detail=model_unavailable_detail(e)) from e
    except Exception as e:
        logger.error("Chat failed", question=question, error=str(e))
        raise HTTPException(status_code=500, detail=f"Error during chat: {str(e)}") from e


def _stream_answer(tokens: Iterator[str], complete: Callable[[], str]) -> Generator[str, None, None]:
    """Yield token events, or one answer event when the provider cannot stream."""
    try:
        for token in tokens:
            yield _format_sse({"type": "token", "content": token})
    except NotImplementedError:
        yield _format_sse({"type": "answer", "content": complete()})


def _stream_chat_events(
    question: str,
    history: list[dict],
    top_k: int,
    similarity_threshold: float,
    direct: bool,
) -> Generator[str, None, None]:
    """Yield the source and answer events of a chat response."""
    if direct:
        yield _format_sse({"type": "sources", "sources": [], "chunks_retrieved": 0, "direct": True})
        yield from _stream_answer(
            orchestrator.generate_direct_stream(question, history),
            lambda: orchestrator.generate_direct(question, history),
        )
        return

    query_id = new_query_id()
    chunks = orchestrator.retrieve_relevant_chunks(
        question, top_k=top_k, similarity_threshold=similarity_threshold, query_id=query_id
    )
    if not chunks:
        yield _format_sse({"type": "answer", "content": "I couldn't find relevant information to answer your question."})
        yield _format_sse({"type": "sources", "sources": [], "chunks_retrieved": 0})
        return

    yield _format_sse({"type": "sources", "sources": _sources(chunks), "chunks_retrieved": len(chunks)})
    yield from _stream_answer(
        orchestrator.generate_answer_stream(question, chunks, conversation_history=history or None, query_id=query_id),
        lambda: orchestrator.generate_answer(question, chunks, conversation_history=history or None, query_id=query_id),
    )


def _stream_chat_response(
    question: str,
    history: list[dict],
    top_k: int,
    similarity_threshold: float,
    *,
    direct: bool = False,
) -> Generator[str, None, None]:
    """Yield SSE events for a streaming chat response; the last event is always ``done``."""
    llm_config = get_llm_config()
    logger.info("Chat stream started", question=question, backend=llm_config.backend_model_pair, direct=direct)
    try:
        yield from _stream_chat_events(question, history, top_k, similarity_threshold, direct)
    except Exception as e:
        # The response status is already sent, so the failure has to be an event.
        logger.error("Chat stream failed", question=question, error=str(e))
        yield _format_sse({"type": "error", "content": f"Error during chat. {INTERNAL_ERROR}"})
    yield _format_sse({"type": "done"})


@router.post("/stream", dependencies=MAY_ASK)
async def chat_stream(payload: ChatRequest) -> StreamingResponse:
    """Stream chat response as Server-Sent Events (SSE)."""
    if not payload.messages:
        raise HTTPException(status_code=400, detail="At least one message is required")
    last_msg = payload.messages[-1]
    if last_msg.role != "user":
        raise HTTPException(status_code=400, detail="Last message must be from user")
    question = last_msg.content.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Last message content must not be empty")

    get_metrics().record_query()
    history = [{"role": m.role, "content": m.content} for m in payload.messages[:-1]]

    return StreamingResponse(
        _stream_chat_response(
            question,
            history,
            top_k=payload.top_k,
            similarity_threshold=payload.similarity_threshold,
            direct=payload.direct,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
