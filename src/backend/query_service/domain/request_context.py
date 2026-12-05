"""Facts about the current request that adapters need without passing them through every call."""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

# The user as the auth service describes them, or None without sign-in.
signed_in_user: ContextVar[dict[str, Any] | None] = ContextVar("signed_in_user", default=None)
