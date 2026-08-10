"""Minimal RBAC for pilot deployments."""

from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    VIEWER = "viewer"
    OPERATOR = "operator"
    REVIEWER = "reviewer"
    ADMIN = "admin"


# action → minimum role
_POLICY: dict[str, Role] = {
    "manifest.read": Role.VIEWER,
    "manifest.verify": Role.OPERATOR,
    "gate.enforce": Role.OPERATOR,
    "escalation.list": Role.REVIEWER,
    "escalation.approve": Role.REVIEWER,
    "keys.rotate": Role.ADMIN,
    "audit.export": Role.ADMIN,
}

_RANK = {
    Role.VIEWER: 1,
    Role.OPERATOR: 2,
    Role.REVIEWER: 3,
    Role.ADMIN: 4,
}


class AuthorizationError(PermissionError):
    pass


def authorize(role: Role | str, action: str) -> None:
    need = _POLICY.get(action)
    if need is None:
        raise AuthorizationError(f"unknown action: {action}")
    have = Role(role)
    if _RANK[have] < _RANK[need]:
        raise AuthorizationError(f"role {have.value} cannot perform {action} (need {need.value})")
