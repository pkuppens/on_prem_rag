"""Anti-Corruption Layer adapter to the Access Control BC.

The auth service stores a user's roles as text; this adapter maps them to the roles of the Access Control BC.
"""

from __future__ import annotations

import os

from backend.access_control.domain.value_objects import Permission, Role, get_role_permissions
from backend.query_service.ports.access_control import IAccessControlCheck

# The role the auth service gives every account it creates. Registration is open, so it holds no permission by itself.
UNASSIGNED_ROLE = "user"


def _role(name: str) -> Role | None:
    name = name.strip().lower()
    if name == UNASSIGNED_ROLE:
        name = os.getenv("AUTH_DEFAULT_ROLE", "").strip().lower()
    try:
        role = Role(name)
    except ValueError:
        return None
    # Documents are not linked to patients, so "own records only" cannot be enforced: a patient gets no access.
    return None if role is Role.PATIENT else role


class AccessControlAdapter(IAccessControlCheck):
    """Decide by the permissions of the Access Control BC; unknown roles hold none."""

    def check_permission(self, roles: str, permission_name: str) -> bool:
        permission = Permission[permission_name]
        known = (_role(name) for name in roles.split(","))
        return any(role and get_role_permissions(role).has_permission(permission) for role in known)
