import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import create_app
from app.modules.users.models import Role
from tests.factories import make_school_set
from tests.rbac_matrix import ID, PUBLIC, RULES, Rule

_PARAM = re.compile(r"\{[^}]+\}")


def _concrete(path: str) -> str:
    return _PARAM.sub(ID, path)


def _all_routes() -> set[tuple[str, str]]:
    """Every (METHOD, path) the app serves, read from the OpenAPI schema (public API; FastAPI
    no longer flattens included routers into app.routes)."""
    schema = create_app().openapi()
    return {
        (method.upper(), path)
        for path, operations in schema["paths"].items()
        for method in operations
        if method in {"get", "post", "put", "patch", "delete"}
    }


def test_every_route_is_in_the_rbac_matrix() -> None:
    declared = {(r.method, r.path) for r in RULES} | PUBLIC
    routes = _all_routes()
    assert len(routes) > 10
    missing = sorted(routes - declared)
    stale = sorted(declared - routes)
    assert not missing, f"Add these endpoints to tests/rbac_matrix.py: {missing}"
    assert not stale, f"Matrix lists endpoints that no longer exist: {stale}"


@pytest.mark.parametrize("rule", RULES, ids=lambda r: f"{r.method} {r.path}")
def test_role_gate(rule: Rule, client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    if rule.flags:
        switched = client.patch(
            "/api/v1/feature-flags",
            json={"flags": dict.fromkeys(rule.flags, True)},
            headers=cast.headers(Role.HEADMASTER),
        )
        assert switched.status_code == 200, switched.text
    for role in Role:
        response = client.request(
            rule.method, _concrete(rule.path), json=rule.json, headers=cast.headers(role)
        )
        if role.value in rule.allowed:
            assert response.status_code not in (401, 403), (
                f"{role} should pass the gate for {rule.method} {rule.path}: "
                f"{response.status_code} {response.text}"
            )
        else:
            assert response.status_code == 403, (
                f"{role} must be refused on {rule.method} {rule.path}: "
                f"{response.status_code} {response.text}"
            )
            assert response.json()["error"]["code"] in ("FORBIDDEN", "FEATURE_DISABLED")


@pytest.mark.parametrize("rule", RULES, ids=lambda r: f"{r.method} {r.path}")
def test_anonymous_is_rejected(rule: Rule, client: TestClient) -> None:
    response = client.request(rule.method, _concrete(rule.path), json=rule.json)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"
