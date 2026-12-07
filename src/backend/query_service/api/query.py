"""Query API endpoints for the Query Service.

Same URL paths as the original rag_pipeline/api/query.py for backward compatibility.
Provides endpoints for querying the document store using semantic search.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.rag_pipeline.config.model_store import store_config_for
from backend.rag_pipeline.config.parameter_sets import DEFAULT_PARAM_SET_NAME, get_param_set
from backend.rag_pipeline.utils.logging import StructuredLogger
from backend.retrieval import create_retrieval_service

from .metrics import get_metrics
from .permissions import MAY_READ

logger = StructuredLogger(__name__)
router = APIRouter(prefix="/api/v1/retrieval", tags=["retrieval"])


class QueryRequest(BaseModel):
    """Payload for the query endpoint."""

    query: str
    params_name: str | None = None
    top_k: int | None = None


@router.post("/chunks", dependencies=MAY_READ)
async def query_documents(payload: QueryRequest) -> dict:
    """Return matching chunks for a query."""
    if not payload.query:
        raise HTTPException(status_code=400, detail="Query must not be empty")

    params = get_param_set(payload.params_name or DEFAULT_PARAM_SET_NAME)
    top_k = payload.top_k if payload.top_k is not None else params.retrieval.top_k

    try:
        get_metrics().record_query()
        store = store_config_for(params.embedding.model_name)  # the vectors of this model only
        service = create_retrieval_service(
            strategy="dense",
            model_name=params.embedding.model_name,
            persist_dir=str(store.persist_directory),
            collection_name=store.collection_name,
        )
        chunks = service.retrieve(payload.query, top_k=top_k)
        return {"primary_result": chunks[0]["text"] if chunks else "", "all_results": chunks}
    except Exception as e:
        logger.error("Error during query", query=payload.query, error=str(e))
        raise HTTPException(status_code=500, detail=f"Error during query: {str(e)}") from e
