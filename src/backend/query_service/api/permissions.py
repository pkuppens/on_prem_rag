"""Route dependencies that authorise the signed-in user (ADR 0001).

They apply when sign-in is required (``AUTH_REQUIRED=true``); without an identity there is nothing to authorise.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException

from backend.llm_gateway.infrastructure.config import CLOUD_BACKENDS, get_llm_config
from backend.query_service.adapters.access_control import AccessControlAdapter
from backend.query_service.domain.request_context import signed_in_user
from backend.query_service.ports.access_control import IAccessControlCheck

from .middleware.authentication import authentication_required

access_control: IAccessControlCheck = AccessControlAdapter()


def _check(permission_name: str) -> None:
    if not authentication_required():
        return
    user = signed_in_user.get() or {}
    if not access_control.check_permission(str(user.get("roles", "")), permission_name):
        raise HTTPException(status_code=403, detail="Your role does not permit this action")


async def _read() -> None:
    _check("READ_ALL_RECORDS")


async def _write() -> None:
    _check("WRITE_RECORDS")


async def _ask() -> None:
    _check("READ_ALL_RECORDS")
    _check("QUERY_CLOUD_LLM" if get_llm_config().backend in CLOUD_BACKENDS else "QUERY_LOCAL_LLM")


MAY_READ = [Depends(_read)]
MAY_WRITE = [Depends(_write)]
MAY_ASK = [Depends(_ask)]
