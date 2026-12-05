"""RFC 7807 Problem Details exception handlers for the Query Service API.

Same handlers as the original rag_pipeline/api/exception_handlers.py.
"""

from __future__ import annotations

import os

from fastapi import Request, status
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.responses import JSONResponse

from backend.rag_pipeline.utils.logging import StructuredLogger

PROBLEM_JSON = "application/problem+json"
INTERNAL_ERROR = "An internal error occurred. The server log has the details."

logger = StructuredLogger(__name__)


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Convert HTTPException to RFC 7807 Problem Details format."""
    detail = exc.detail
    # The detail of a 500 carries exception text (paths, internals): it goes to the log, not to the caller.
    if exc.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR and os.getenv("ENVIRONMENT") != "development":
        logger.error("Server error", path=request.url.path, detail=str(exc.detail))
        detail = INTERNAL_ERROR
    content = {
        "type": "about:blank",
        "title": detail if isinstance(detail, str) else "HTTP Error",
        "status": exc.status_code,
        "detail": detail,
        "instance": str(request.url.path),
    }
    return JSONResponse(
        status_code=exc.status_code,
        content=content,
        media_type=PROBLEM_JSON,
    )


def _sanitize_validation_errors(errors: list[dict]) -> list[dict]:
    """Make validation errors JSON-serializable by replacing non-serializable ctx values."""
    sanitized = []
    for err in errors:
        err_copy = err.copy()
        if "ctx" in err_copy and err_copy["ctx"]:
            ctx = {}
            for k, v in err_copy["ctx"].items():
                ctx[k] = str(v) if v is not None and not isinstance(v, (str, int, float, bool)) else v
            err_copy["ctx"] = ctx
        sanitized.append(err_copy)
    return sanitized


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Convert RequestValidationError to RFC 7807 Problem Details format."""
    errors = exc.errors()
    sanitized_errors = _sanitize_validation_errors(errors)
    detail = errors[0].get("msg", "Validation error") if errors else "Validation error"
    content = {
        "type": "about:blank",
        "title": "Validation Error",
        "status": status.HTTP_422_UNPROCESSABLE_ENTITY,
        "detail": detail,
        "instance": str(request.url.path),
        "errors": sanitized_errors,
    }
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=content,
        media_type=PROBLEM_JSON,
    )
