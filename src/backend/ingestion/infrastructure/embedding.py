"""Embedding infrastructure — generates vector embeddings for chunks.

Uses ``EmbeddingProvider`` from the LLM Gateway BC (via the domain port)
to generate embeddings, avoiding direct coupling to embedding model
implementations.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from backend.ingestion.domain.value_objects import Chunk
from backend.llm_gateway.domain.interfaces import EmbeddingProvider

logger = logging.getLogger(__name__)


def generate_embeddings(
    chunks: list[Chunk],
    embedding_provider: EmbeddingProvider,
    *,
    progress_callback: Callable[[float], None] | None = None,
) -> list[list[float]]:
    """Generate embeddings for a list of domain ``Chunk`` objects.

    Args:
        chunks: Domain ``Chunk`` objects with text to embed; none of them empty.
        embedding_provider: The ``EmbeddingProvider`` from LLM Gateway.
        progress_callback: Optional callback(progress 0.0-1.0).

    Returns:
        List of embedding vectors, one per chunk, in the same order.

    Raises:
        Exception: Whatever the provider raises. Skipping a chunk would pair later vectors with the wrong text.
    """
    if not chunks:
        return []

    embeddings: list[list[float]] = []

    for i, chunk in enumerate(chunks):
        embeddings.append(embedding_provider.get_text_embedding(chunk.text.strip()))

        if progress_callback and (i % 10 == 0 or i == len(chunks) - 1):
            progress_callback((i + 1) / len(chunks))

    logger.debug("Generated %d embeddings", len(embeddings))
    return embeddings
