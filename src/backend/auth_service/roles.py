"""Which role names exist, and which combinations of roles are allowed.

Roles are stored as a comma separated text on the user. ``user`` is the role of a new account: it permits nothing.
"""

from __future__ import annotations

from backend.access_control.domain.value_objects import Permission, Role, get_role_permissions

UNASSIGNED_ROLE = "user"
KNOWN_ROLES = frozenset({UNASSIGNED_ROLE, *(role.value for role in Role)})


def parse_roles(text: str) -> list[str]:
    """Split ``"gp, admin"`` into ``["gp", "admin"]``; empty parts are dropped."""
    return [name.strip().lower() for name in text.split(",") if name.strip()]


def validate_roles(names: list[str]) -> str | None:
    """Return why ``names`` is not allowed, or ``None`` when it is fine."""
    if not names:
        return "A user needs at least one role"
    unknown = sorted(set(names) - KNOWN_ROLES)
    if unknown:
        return f"Unknown role: {', '.join(unknown)}"
    # Separation of duties (see access_control): whoever reads the audit trail does nothing else.
    if Role.AUDITOR.value in names and len(set(names)) > 1:
        return "The auditor role cannot be combined with another role"
    return None


def may_manage_users(roles: str) -> bool:
    """True when any of the roles holds the permission to manage users."""
    for name in parse_roles(roles):
        if name in KNOWN_ROLES and name != UNASSIGNED_ROLE:
            if get_role_permissions(Role(name)).has_permission(Permission.MANAGE_USERS):
                return True
    return False
