"""IAccessControlCheck port — interface for Access Control BC.

The Query Service uses this port to verify that the roles of a signed-in user permit an action.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class IAccessControlCheck(ABC):
    """Port for checking access permissions."""

    @abstractmethod
    def check_permission(self, roles: str, permission_name: str) -> bool:
        """Whether one of ``roles`` (comma separated) holds the permission named ``permission_name``."""
