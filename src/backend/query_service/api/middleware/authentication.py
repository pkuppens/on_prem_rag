"""Sign-in requirement for the query service (SR-007, ADR 0001).

Off by default. With ``AUTH_REQUIRED=true`` every ``/api/v1`` route except the health checks needs a session token of
the auth service (``AUTH_SERVICE_URL``), sent as ``Authorization: Bearer <token>``.
"""

from __future__ import annotations

import os

import httpx
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from backend.query_service.domain.request_context import signed_in_user
from backend.rag_pipeline.utils.logging import StructuredLogger

from ..exception_handlers import PROBLEM_JSON

logger = StructuredLogger(__name__)

DEFAULT_AUTH_SERVICE_URL = "http://localhost:9181"


def authentication_required() -> bool:
    return os.getenv("AUTH_REQUIRED", "false").strip().lower() in ("1", "true", "yes")


def _is_protected(path: str) -> bool:
    return path.startswith("/api/v1/") and path != "/api/v1/health" and not path.startswith("/api/v1/health/")


def _problem(request: Request, status: int, detail: str) -> JSONResponse:
    content = {"type": "about:blank", "title": detail, "status": status, "detail": detail, "instance": request.url.path}
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(content, status_code=status, headers=headers, media_type=PROBLEM_JSON)


async def fetch_signed_in_user(token: str) -> tuple[dict | None, tuple[int, str] | None]:
    """Ask the auth service who owns ``token``: ``(user, None)``, or ``(None, (status, message))`` when refused."""
    url = os.getenv("AUTH_SERVICE_URL", DEFAULT_AUTH_SERVICE_URL).rstrip("/") + "/me"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            answer = await client.get(url, headers={"Authorization": f"Bearer {token.strip()}"})
    except httpx.HTTPError as e:
        logger.error("Auth service not reachable", url=url, error=str(e))
        return None, (503, "Sign-in cannot be checked at the moment")
    if answer.status_code == 401:
        return None, (401, "Invalid or expired session")
    if answer.status_code != 200:
        logger.error("Auth service failed to check a session", url=url, status=answer.status_code)
        return None, (503, "Sign-in cannot be checked at the moment")
    return answer.json(), None


class AuthenticationMiddleware(BaseHTTPMiddleware):
    """Check the session token with the auth service and make the signed-in user known to the request."""

    async def dispatch(self, request: Request, call_next) -> Response:
        if not authentication_required() or request.method == "OPTIONS" or not _is_protected(request.url.path):
            return await call_next(request)

        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            return _problem(request, 401, "Sign in required")

        user, failure = await fetch_signed_in_user(token)
        if failure:
            return _problem(request, *failure)

        signed_in_user.set(user)
        return await call_next(request)
