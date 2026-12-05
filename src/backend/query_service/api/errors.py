"""Error details shared by the query routes."""

from typing import Any

from backend.rag_pipeline.core.llm_providers import ModelNotFoundError


def model_unavailable_detail(error: ModelNotFoundError) -> dict[str, Any]:
    """Problem detail telling an operator which model is missing and how to get it."""
    return {
        "error": "LLM model not available",
        "model": error.model_name,
        "remediation": [
            f"Pull the model: ollama pull {error.model_name}",
            "Or set OLLAMA_MODEL to an available model (e.g. llama3.2:1b)",
            "List available models: ollama list",
        ],
        "raw_error": error.raw_error[:200] if error.raw_error else None,
    }
