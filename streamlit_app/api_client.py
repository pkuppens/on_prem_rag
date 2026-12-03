"""HTTP client for the QA endpoint, with caching of identical queries (#206, #207)."""

from __future__ import annotations

import logging
import os
import time

import httpx
import streamlit as st

DEFAULT_API_URL = "http://localhost:8000"
QA_PATH = "/api/v1/qa"
REQUEST_TIMEOUT_S = 120.0  # local LLM generation can be slow

logger = logging.getLogger(__name__)


class BackendError(Exception):
    """The QA backend was unreachable or returned an error."""


def get_api_url() -> str:
    """Return the backend base URL from ON_PREM_RAG_API_URL, defaulting to localhost."""
    return os.environ.get("ON_PREM_RAG_API_URL", DEFAULT_API_URL).rstrip("/")


def describe_http_error(response: httpx.Response) -> str:
    """Turn an error response into a message, including the backend's remediation steps when present."""
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    if isinstance(detail, dict):
        steps = "".join(f"\n- {step}" for step in detail.get("remediation", []))
        return f"Backend returned {response.status_code}: {detail.get('error', detail)}{steps}"
    return f"Backend returned {response.status_code}: {detail or response.text[:300]}"


def ask_backend(api_url: str, payload: dict) -> dict:
    """POST the payload to the QA endpoint and return the parsed response.

    Raises:
        BackendError: on connection failure, timeout, or a non-2xx response.
    """
    logger.info("Calling backend %s%s with %s", api_url, QA_PATH, payload)
    try:
        response = httpx.post(f"{api_url}{QA_PATH}", json=payload, timeout=REQUEST_TIMEOUT_S)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as e:
        raise BackendError(describe_http_error(e.response)) from e
    except httpx.TimeoutException as e:
        raise BackendError(
            f"Backend at {api_url} did not answer within {REQUEST_TIMEOUT_S:.0f} s. "
            "The local LLM may still be loading; try again, or check that Ollama is running (ollama ps)."
        ) from e
    except httpx.HTTPError as e:
        raise BackendError(
            f"Could not reach backend at {api_url}: {e}\n"
            "- Start it: uv run start-backend\n"
            "- Or set ON_PREM_RAG_API_URL (docker-compose stack: http://localhost:9180)"
        ) from e


@st.cache_data(show_spinner=False, max_entries=100)
def _cached_ask(api_url: str, payload: dict, _misses: list) -> tuple[dict, float]:
    """Call the backend once per (api_url, payload); `_misses` is not part of the cache key."""
    _misses.append(True)
    start = time.perf_counter()
    result = ask_backend(api_url, payload)
    return result, time.perf_counter() - start


def query(api_url: str, question: str, strategy: str, top_k: int, similarity_threshold: float) -> dict:
    """Ask a question, reusing the cached response for an identical query.

    Returns:
        The backend response plus `seconds` (round-trip time of the original call) and `cached`.

    Raises:
        BackendError: see `ask_backend`. Errors are not cached.
    """
    payload = {"question": question, "strategy": strategy, "top_k": top_k, "similarity_threshold": similarity_threshold}
    misses: list = []
    result, seconds = _cached_ask(api_url, payload, misses)
    return {**result, "seconds": seconds, "cached": not misses}


def clear_cache() -> None:
    """Forget cached responses, e.g. after ingesting documents."""
    _cached_ask.clear()
