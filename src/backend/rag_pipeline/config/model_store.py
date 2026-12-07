"""Where the vectors of one embedding model live.

Vectors of different embedding models cannot be compared, so every model gets a collection of its own. Models can be
used side by side (to compare speed and accuracy) without ever mixing their vectors.
"""

from __future__ import annotations

import re

from backend.rag_pipeline.config.parameter_sets import DEFAULT_PARAM_SET_NAME, PARAMETER_SETS
from backend.retrieval.infrastructure.vector_store_config import VectorStoreConfig


def collection_name_for(model: str) -> str:
    """Name of the collection holding the vectors of ``model``.

    The model of the default parameter set keeps the plain ``CHROMA_COLLECTION`` name, so data stored before models
    were separated stays reachable. Any other model gets the name with a part naming the model.
    """
    base = VectorStoreConfig().collection_name
    if model == PARAMETER_SETS[DEFAULT_PARAM_SET_NAME].embedding.model_name:
        return base
    return f"{base}.{re.sub(r'[^A-Za-z0-9]+', '-', model).strip('-')}"


def store_config_for(model: str) -> VectorStoreConfig:
    """Vector store configuration for ``model``: same store, the collection of that model."""
    return VectorStoreConfig(collection_name=collection_name_for(model), embedding_model=model)
