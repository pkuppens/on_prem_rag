"""QueryOrchestrator — full RAG workflow orchestration.

This is the flagship application service of the Query Service BC.
It coordinates the entire RAG query workflow:
1. Accept a question
2. (Optional) Check access control
3. (Optional) Sanitize PII
4. Retrieve relevant context from the Retrieval BC
5. Build a prompt with context + history
6. Generate an answer via the LLM Gateway BC
7. Format the answer with citations
8. (Optional) Log to the Audit Trail BC
9. Return the result

Refactored from rag_pipeline/core/qa_system.py to use port-based
dependencies instead of concrete imports.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Generator
from typing import Any

from backend.llm_gateway.domain.value_objects import ModelNotFoundError
from backend.query_service.application.answer_formatter import AnswerFormatter
from backend.query_service.application.prompt_builder import PromptBuilder
from backend.query_service.domain.aggregates import Conversation
from backend.query_service.domain.entities import Answer, Query
from backend.query_service.domain.interfaces import IQueryOrchestrator
from backend.query_service.domain.value_objects import QueryIntent
from backend.rag_pipeline.config.parameter_sets import DEFAULT_PARAM_SET_NAME, get_param_set
from backend.rag_pipeline.utils.logging import StructuredLogger

from ..ports.access_control import IAccessControlCheck
from ..ports.audit import IAuditTrail
from ..ports.llm_gateway import ICompletionService
from ..ports.privacy import IPrivacySanitizer
from ..ports.retrieval import IRetrievalService

logger = StructuredLogger(__name__)


def new_query_id() -> str:
    """Identifier that groups the audit events of one question."""
    return uuid.uuid4().hex


class QueryOrchestrator(IQueryOrchestrator):
    """Orchestrates the full RAG query workflow.

    Coordinates retrieval, LLM generation, prompt building, and answer
    formatting using port-based dependencies for loose coupling.

    Usage:
        orchestrator = QueryOrchestrator(
            retrieval_service=my_retrieval_adapter,
            completion_service=my_llm_adapter,
        )
        result = orchestrator.ask_question("What is RAG?")
    """

    def __init__(
        self,
        retrieval_service: IRetrievalService | None = None,
        completion_service: ICompletionService | None = None,
        prompt_builder: PromptBuilder | None = None,
        answer_formatter: AnswerFormatter | None = None,
        access_control: IAccessControlCheck | None = None,
        privacy_sanitizer: IPrivacySanitizer | None = None,
        audit_trail: IAuditTrail | None = None,
        prompt_filter: Callable[[str], str] | None = None,
    ) -> None:
        """Initialize the orchestrator with port-based dependencies.

        Args:
            retrieval_service: Port to the Retrieval BC. If None, creates
                a default adapter from environment config.
            completion_service: Port to the LLM Gateway BC. If None,
                creates a default adapter from environment config.
            prompt_builder: Prompt construction logic.
            answer_formatter: Answer post-processing logic.
            access_control: Optional port to Access Control BC.
            privacy_sanitizer: Optional port to Privacy Guard BC.
            audit_trail: Optional port to Audit Trail BC.
            prompt_filter: Applied to every prompt before it goes to the language model.
        """
        # An injected retrieval service is used for every question; otherwise one per parameter set is made on demand.
        self._fixed_retrieval = retrieval_service
        self._retrievals: dict[str, IRetrievalService] = {}
        self._retrieval = retrieval_service or self._create_default_retrieval()
        self._llm = completion_service or self._create_default_llm()
        self._prompt_builder = prompt_builder or PromptBuilder()
        self._answer_formatter = answer_formatter or AnswerFormatter()
        self._access_control = access_control
        self._privacy = privacy_sanitizer
        self._audit = audit_trail
        self._prompt_filter = prompt_filter or (lambda prompt: prompt)

    # --- Public API (IQueryOrchestrator implementation) ---

    def ask_question(
        self,
        question: str,
        top_k: int = 5,
        similarity_threshold: float = 0.7,
        strategy: str | None = None,
        params_name: str | None = None,
    ) -> dict[str, Any]:
        """Ask a question and get an answer with sources.

        Implements the full RAG workflow: validate → retrieve → generate → format.

        Args:
            question: The question to ask.
            top_k: Maximum number of chunks to retrieve.
            similarity_threshold: Minimum similarity score for results.
            strategy: Optional retrieval strategy override.
            params_name: Parameter set whose embedding model is used; only documents uploaded with that model are found.

        Returns:
            Dict containing answer, sources, confidence, and metadata.
        """
        if not question.strip():
            raise ValueError("Question cannot be empty")

        try:
            query_id = new_query_id()
            chunks = self.retrieve_relevant_chunks(
                question, top_k, similarity_threshold, strategy=strategy, query_id=query_id, params_name=params_name
            )

            if not chunks:
                logger.info(
                    "RAG flow: retrieve->fallback (0 chunks matched)",
                    question=question[:60],
                )
                return self._no_answer_response()

            answer_text = self.generate_answer(question, chunks, query_id=query_id)
            answer = self._answer_formatter.format_answer(answer_text, chunks)

            logger.info(
                "Question answered successfully",
                question=question,
                answer_length=len(answer.text),
                sources_count=len(answer.citations),
                confidence=answer.confidence.label,
            )

            return answer.to_dict()

        except ModelNotFoundError:
            raise  # the API answers this one with remediation steps
        except Exception as e:
            logger.error("Error during question answering", question=question, error=str(e))
            raise RuntimeError(f"Failed to answer question: {str(e)}") from e

    def retrieve_relevant_chunks(
        self,
        question: str,
        top_k: int = 5,
        similarity_threshold: float = 0.7,
        strategy: str | None = None,
        query_id: str | None = None,
        params_name: str | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve relevant document chunks for a question.

        Uses configured retrieval strategy with optional re-ranking and MMR.

        Args:
            question: The question to search for.
            top_k: Maximum number of chunks to retrieve.
            similarity_threshold: Minimum similarity score.
            strategy: Optional strategy override. When None, uses env or default.
            query_id: Groups the audit events of one question; generated when omitted.

        Returns:
            List of relevant chunks with metadata.

        Raises:
            ValueError: If question is empty.
            RuntimeError: If retrieval fails.
        """
        if not question.strip():
            raise ValueError("Question cannot be empty")

        query_id = query_id or new_query_id()
        self._audit_question(query_id, question)
        try:
            params = get_param_set(params_name or DEFAULT_PARAM_SET_NAME)
            ret = params.retrieval
            strategy = strategy or os.getenv("RETRIEVAL_STRATEGY", ret.strategy)

            filtered_results = self._retrieval_for(params_name).retrieve(
                query=question,
                top_k=top_k,
                similarity_threshold=similarity_threshold,
                strategy=strategy,
            )

            logger.info(
                "Retrieved chunks for question",
                question=question,
                total_results=len(filtered_results),
                strategy=strategy,
                threshold=similarity_threshold,
            )

            if self._audit:
                names = [str(chunk.get("document_name", "")) for chunk in filtered_results]
                self._audit.log_retrieval(query_id, len(filtered_results), strategy, names)
            return filtered_results

        except Exception as e:
            self._audit_error(query_id, e, "retrieval")
            logger.error("Error during chunk retrieval", question=question, error=str(e))
            raise RuntimeError(f"Failed to retrieve relevant chunks: {str(e)}") from e

    def generate_answer(
        self,
        question: str,
        context_chunks: list[dict[str, Any]],
        conversation_history: list[dict[str, str]] | None = None,
        query_id: str | None = None,
    ) -> str:
        """Generate an answer using LLM based on question and context.

        Args:
            question: The question to answer.
            context_chunks: Relevant document chunks as context.
            conversation_history: Optional prior messages for multi-turn context.
            query_id: Groups the audit events of one question; generated when omitted.

        Returns:
            Generated answer text.

        Raises:
            ValueError: If question is empty or no context provided.
            RuntimeError: If LLM generation fails.
        """
        if not question.strip():
            raise ValueError("Question cannot be empty")

        if not context_chunks:
            raise ValueError("Context chunks are required for answer generation")

        query_id = query_id or new_query_id()
        try:
            prompt = self._prompt_builder.build_qa_prompt(question, context_chunks, conversation_history)
            answer = self._llm.generate(self._prompt_filter(prompt))

            logger.info(
                "Generated answer",
                question=question,
                context_chunks=len(context_chunks),
                answer_length=len(answer),
            )

            self._audit_answer(query_id, answer.strip())
            return answer.strip()

        except ModelNotFoundError as e:
            self._audit_error(query_id, e, "generation")
            raise  # the API answers this one with remediation steps
        except Exception as e:
            self._audit_error(query_id, e, "generation")
            logger.error("Error during answer generation", question=question, error=str(e))
            raise RuntimeError(f"Failed to generate answer: {str(e)}") from e

    def generate_answer_stream(
        self,
        question: str,
        context_chunks: list[dict[str, Any]],
        conversation_history: list[dict[str, str]] | None = None,
        query_id: str | None = None,
    ) -> Generator[str, None, None]:
        """Stream answer tokens from LLM.

        Args:
            question: The question to answer.
            context_chunks: Relevant document chunks as context.
            conversation_history: Optional prior messages.
            query_id: Groups the audit events of one question; generated when omitted.

        Yields:
            Answer text chunks as they arrive from the LLM provider.

        Raises:
            ValueError: If question is empty or no context provided.
            NotImplementedError: If provider does not support streaming.
        """
        if not question.strip():
            raise ValueError("Question cannot be empty")
        if not context_chunks:
            raise ValueError("Context chunks are required for answer generation")

        prompt = self._prompt_builder.build_qa_prompt(question, context_chunks, conversation_history)
        yield from self._audited_stream(query_id or new_query_id(), prompt)

    def generate_direct(self, question: str, conversation_history: list[dict[str, str]] | None = None) -> str:
        """Answer from the language model alone, without retrieved context."""
        query_id = new_query_id()
        self._audit_question(query_id, question)
        try:
            prompt = self._prompt_builder.build_direct_prompt(question, conversation_history)
            answer = self._llm.generate(self._prompt_filter(prompt)).strip()
        except Exception as e:
            self._audit_error(query_id, e, "generation")
            raise
        self._audit_answer(query_id, answer)
        return answer

    def generate_direct_stream(
        self, question: str, conversation_history: list[dict[str, str]] | None = None
    ) -> Generator[str, None, None]:
        """Stream an answer from the language model alone, without retrieved context."""
        query_id = new_query_id()
        self._audit_question(query_id, question)
        prompt = self._prompt_builder.build_direct_prompt(question, conversation_history)
        yield from self._audited_stream(query_id, prompt)

    # --- Domain workflow with Conversation aggregate ---

    def process_in_conversation(
        self,
        conversation: Conversation,
        question_text: str,
        top_k: int = 5,
        similarity_threshold: float = 0.7,
        strategy: str | None = None,
    ) -> Answer:
        """Process a question within a Conversation aggregate.

        This method uses the full domain workflow with events:
        1. Record the query in the conversation
        2. Apply access control and PII sanitization
        3. Retrieve context
        4. Generate answer
        5. Record the answer

        Args:
            conversation: The Conversation aggregate.
            question_text: The question text.
            top_k: Maximum chunks to retrieve.
            similarity_threshold: Minimum similarity score.
            strategy: Optional retrieval strategy.

        Returns:
            Answer entity with citations and confidence.
        """
        query = Query(
            text=question_text,
            query_id=f"q_{len(conversation.messages)}_{id(conversation)}",
            session_id=conversation.session_id,
            user_id=conversation.user_id,
        )

        # 1. Record query and emit QueryReceived event
        conversation.add_query(query)

        # 2. (Optional) Sanitize PII
        sanitized_question = question_text
        if self._privacy:
            sanitized_question, pii_meta = self._privacy.sanitize(question_text)
            if pii_meta.get("pii_detected", 0) > 0:
                logger.info("PII sanitized", question=question_text[:60], pii_count=pii_meta["pii_detected"])

        # 3. Retrieval
        chunks = self.retrieve_relevant_chunks(sanitized_question, top_k, similarity_threshold, strategy=strategy)

        if not chunks:
            conversation.add_context_retrieved(query.query_id, chunks, strategy or "dense")
            answer = Answer.no_answer()
            conversation.add_answer(query, answer, chunks)
            return answer

        conversation.add_context_retrieved(query.query_id, chunks, strategy or "dense")

        # 4. Generate answer
        ctx = conversation.get_context()
        answer_text = self.generate_answer(sanitized_question, chunks, conversation_history=ctx.to_list())

        # 5. Format answer with citations
        answer = self._answer_formatter.format_answer(answer_text, chunks)
        conversation.add_answer(query, answer, chunks)

        return answer

    # --- Private helpers ---

    def _audit_question(self, query_id: str, question: str) -> None:
        if self._audit:
            self._audit.log_query_received(query_id, question)

    def _audit_answer(self, query_id: str, answer: str) -> None:
        if self._audit:
            self._audit.log_answer(query_id, answer)

    def _audit_error(self, query_id: str, error: BaseException, stage: str) -> None:
        if self._audit:
            self._audit.log_error(query_id, type(error).__name__, stage)

    def _audited_stream(self, query_id: str, prompt: str) -> Generator[str, None, None]:
        """Stream the answer to ``prompt`` and record it, or why it stayed incomplete."""
        parts: list[str] = []
        try:
            for token in self._llm.generate_stream(self._prompt_filter(prompt)):
                parts.append(token)
                yield token
        except NotImplementedError:
            raise  # not a failure: the caller asks for the whole answer instead
        except (Exception, GeneratorExit) as e:  # GeneratorExit: the client went away
            self._audit_error(query_id, e, "generation")
            raise
        self._audit_answer(query_id, "".join(parts).strip())

    def _no_answer_response(self) -> dict[str, Any]:
        """Create a standardized 'no answer' response."""
        answer = Answer.no_answer()
        return answer.to_dict()

    def _retrieval_for(self, params_name: str | None) -> IRetrievalService:
        """Retrieval over the vectors of the embedding model of ``params_name``, made once per set."""
        name = params_name or DEFAULT_PARAM_SET_NAME
        if self._fixed_retrieval is not None or name == DEFAULT_PARAM_SET_NAME:
            return self._retrieval
        if name not in self._retrievals:
            self._retrievals[name] = self._create_default_retrieval(name)
        return self._retrievals[name]

    def _create_default_retrieval(self, params_name: str = DEFAULT_PARAM_SET_NAME) -> IRetrievalService:
        """Create a RetrievalAdapter for a parameter set from environment config."""
        from backend.query_service.adapters.retrieval import RetrievalAdapter
        from backend.rag_pipeline.config.model_store import store_config_for

        params = get_param_set(params_name)
        ret = params.retrieval
        # The collection of the model of this set: the one its documents were written to, and no other model's.
        store = store_config_for(params.embedding.model_name)
        return RetrievalAdapter(
            strategy=ret.strategy,
            model_name=params.embedding.model_name,
            persist_dir=str(store.persist_directory),
            collection_name=store.collection_name,
            hybrid_alpha=ret.hybrid_alpha,
            use_reranker=ret.use_reranker,
            reranker_model=ret.reranker_model,
            use_mmr=ret.use_mmr,
            mmr_lambda=ret.mmr_lambda,
            rerank_candidates=ret.rerank_candidates,
        )

    def _create_default_llm(self) -> ICompletionService:
        """Create a default LLMCompletionAdapter from environment config."""
        from backend.query_service.adapters.llm import LLMCompletionAdapter

        return LLMCompletionAdapter()


# Backward-compatible alias
QASystem = QueryOrchestrator
