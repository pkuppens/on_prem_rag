"""Vector store configuration (moved from rag_pipeline/config/vector_store.py)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class EmbeddingModelMismatchError(RuntimeError):
    """A collection holds vectors of another embedding model than the one asked for."""


def verify_collection_model(collection: Any, model: str | None) -> None:
    """Refuse to use ``collection`` with ``model`` when it was created for another model.

    Vectors of different models cannot be compared, so mixing them gives wrong rankings without any error. A
    collection without a recorded model (created before models were separated) is accepted.
    """
    recorded = (getattr(collection, "metadata", None) or {}).get("embedding_model")
    if model and recorded and recorded != model:
        raise EmbeddingModelMismatchError(
            f"Collection '{collection.name}' holds vectors of embedding model '{recorded}', not '{model}'. "
            "Use the collection of that model, or upload the documents again with the new model."
        )


def collection_metadata(model: str | None) -> dict[str, str]:
    """Metadata for a new collection: cosine space, and the model when it is known."""
    return {"hnsw:space": "cosine", **({"embedding_model": model} if model else {})}


@dataclass
class VectorStoreConfig:
    """Configuration for vector store selection.

    Fields use ``default_factory`` (not a bare ``os.getenv(...)`` default) so each
    instantiation re-reads the environment. A plain default is evaluated once at
    class-definition/import time and bakes in whatever the env vars were then —
    e.g. test isolation that sets CHROMA_PERSIST_DIR per pytest-xdist worker in
    pytest_configure runs after this module is first imported, so a baked-in
    default would silently ignore it and all workers would share one sqlite file.

    ``collection_name`` is the plain ``CHROMA_COLLECTION``. To store or search the vectors of an embedding model, use
    :func:`backend.rag_pipeline.config.model_store.store_config_for`, which names the collection of that model.
    """

    implementation: str = field(default_factory=lambda: os.getenv("VECTOR_STORE_IMPL", "chroma"))
    host: str | None = field(default_factory=lambda: os.getenv("CHROMA_HOST"))
    port: int | None = field(default_factory=lambda: int(os.getenv("CHROMA_PORT", "0")) or None)
    # PERSIST_DIRECTORY is a legacy alias; ingestion and retrieval must resolve the same directory.
    persist_directory: str | Path = field(
        default_factory=lambda: os.getenv("CHROMA_PERSIST_DIR") or os.getenv("PERSIST_DIRECTORY") or "data/chroma"
    )
    collection_name: str = field(default_factory=lambda: os.getenv("CHROMA_COLLECTION", "documents"))
    # The model whose vectors the collection holds; recorded on creation and checked on every use.
    embedding_model: str | None = None

    def __post_init__(self):
        """Convert persist_directory to Path if it's a string."""
        if isinstance(self.persist_directory, str):
            self.persist_directory = Path(self.persist_directory)
