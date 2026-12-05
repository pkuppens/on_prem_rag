"""Vector store configuration (moved from rag_pipeline/config/vector_store.py)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path


def _default_collection_name() -> str:
    """``CHROMA_COLLECTION``, with a part naming the model when ``EMBEDDING_MODEL`` is set.

    Vectors of different embedding models cannot be compared, so each selected model gets its own collection.
    """
    name = os.getenv("CHROMA_COLLECTION", "documents")
    model = os.getenv("EMBEDDING_MODEL")
    return f"{name}.{re.sub(r'[^A-Za-z0-9]+', '-', model).strip('-')}" if model else name


@dataclass
class VectorStoreConfig:
    """Configuration for vector store selection.

    Fields use ``default_factory`` (not a bare ``os.getenv(...)`` default) so each
    instantiation re-reads the environment. A plain default is evaluated once at
    class-definition/import time and bakes in whatever the env vars were then —
    e.g. test isolation that sets CHROMA_PERSIST_DIR per pytest-xdist worker in
    pytest_configure runs after this module is first imported, so a baked-in
    default would silently ignore it and all workers would share one sqlite file.
    """

    implementation: str = field(default_factory=lambda: os.getenv("VECTOR_STORE_IMPL", "chroma"))
    host: str | None = field(default_factory=lambda: os.getenv("CHROMA_HOST"))
    port: int | None = field(default_factory=lambda: int(os.getenv("CHROMA_PORT", "0")) or None)
    # PERSIST_DIRECTORY is a legacy alias; ingestion and retrieval must resolve the same directory.
    persist_directory: str | Path = field(
        default_factory=lambda: os.getenv("CHROMA_PERSIST_DIR") or os.getenv("PERSIST_DIRECTORY") or "data/chroma"
    )
    collection_name: str = field(default_factory=_default_collection_name)

    def __post_init__(self):
        """Convert persist_directory to Path if it's a string."""
        if isinstance(self.persist_directory, str):
            self.persist_directory = Path(self.persist_directory)
