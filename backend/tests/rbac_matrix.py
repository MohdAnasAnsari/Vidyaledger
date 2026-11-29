"""Every API endpoint x every role (brief §13: table-driven RBAC test).

`allowed` lists the roles that pass the permission gate. For those roles the test only
asserts "not 401/403" (the call may still be 404/422 because ids/bodies are dummies).
Every other role must get 403. test_rbac.py fails if an endpoint is missing here, so new
endpoints can't skip the matrix.
"""

from dataclasses import dataclass, field
from typing import Any

S, T, H = "STUDENT", "TEACHER", "HEADMASTER"
ALL = frozenset({S, T, H})
STAFF = frozenset({T, H})
HM = frozenset({H})


@dataclass(frozen=True)
class Rule:
    method: str
    path: str
    allowed: frozenset[str]
    json: dict[str, Any] | None = field(default=None)


# Endpoints with no user auth (or a different auth scheme), covered by their own tests.
PUBLIC: set[tuple[str, str]] = {
    ("GET", "/health"),
    ("GET", "/api/v1/health"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
}

ID = "00000000-0000-4000-8000-000000000000"

RULES: list[Rule] = [
    # ---- auth / me (any authenticated user)
    Rule("POST", "/api/v1/auth/change-secret", ALL, {"current_secret": "x", "new_secret": "y"}),
    Rule("GET", "/api/v1/me", ALL),
    # ---- school config
    Rule("GET", "/api/v1/settings", HM),
    Rule("PATCH", "/api/v1/settings", HM, {}),
    Rule("GET", "/api/v1/feature-flags", ALL),
    Rule("PATCH", "/api/v1/feature-flags", HM, {"flags": {}}),
    Rule("GET", "/api/v1/sessions", ALL),
    Rule("POST", "/api/v1/sessions", HM, {}),
    Rule("POST", "/api/v1/sessions/{session_id}/make-current", HM),
    # ---- teachers
    Rule("GET", "/api/v1/teachers", HM),
    Rule("POST", "/api/v1/teachers", HM, {}),
    Rule("GET", "/api/v1/teachers/{teacher_id}", HM),
    Rule("PATCH", "/api/v1/teachers/{teacher_id}", HM, {}),
    Rule("POST", "/api/v1/teachers/{teacher_id}/reset-password", HM),
    # ---- audit
    Rule("GET", "/api/v1/audit-logs", HM),
]
