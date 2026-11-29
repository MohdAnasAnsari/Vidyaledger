"""OWASP basics (brief §9; tracker SEC-01, SEC-04)."""

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.search import contains_pattern
from app.main import create_app
from app.modules.students.models import Student
from app.modules.users.models import Role
from tests.factories import make_class, make_school_set, make_student

PROD = {"app_env": "production", "jwt_secret": "j" * 40, "job_token": "k" * 40}
INJECTIONS = [
    "' OR 1=1 --",
    "'; DROP TABLE students; --",
    '" OR ""="',
    "1) UNION SELECT password_hash FROM users --",
    "%' AND pg_sleep(2) --",
    "\\'; SELECT 1; --",
]


def test_security_headers_on_every_api_response(client: TestClient) -> None:
    for path in ("/health", "/api/v1/health", "/api/v1/me", "/api/v1/nope"):
        response = client.get(path)
        assert response.headers["X-Content-Type-Options"] == "nosniff", path
        assert response.headers["X-Frame-Options"] == "DENY", path
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"], path
        assert response.headers["Cache-Control"] == "no-store", path
        assert response.headers["Referrer-Policy"] == "no-referrer", path
    # HSTS only where the API is served over HTTPS (production).
    assert "Strict-Transport-Security" not in client.get("/health").headers
    with TestClient(create_app(Settings(**PROD))) as prod:
        hsts = prod.get("/health").headers["Strict-Transport-Security"]
        assert hsts.startswith("max-age=63072000")


def test_cors_allows_only_the_frontend_origin() -> None:
    settings = Settings(cors_origins=["https://app.example.in"])
    with TestClient(create_app(settings)) as client:
        preflight = {
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        }
        ok = client.options(
            "/api/v1/auth/login", headers={"Origin": "https://app.example.in", **preflight}
        )
        assert ok.status_code == 200
        assert ok.headers["Access-Control-Allow-Origin"] == "https://app.example.in"
        assert ok.headers["Access-Control-Allow-Credentials"] == "true"

        evil = client.options(
            "/api/v1/auth/login", headers={"Origin": "https://evil.example.com", **preflight}
        )
        assert "Access-Control-Allow-Origin" not in evil.headers
        simple = client.get("/health", headers={"Origin": "https://evil.example.com"})
        assert "Access-Control-Allow-Origin" not in simple.headers


def test_injection_strings_in_search_and_filters_are_just_text(
    client: TestClient, db: Session
) -> None:
    """SEC-01: no error leak, no data change, no wildcard tricks."""
    cast = make_school_set(db)
    cls = make_class(db, cast.school)
    make_student(db, cast.school, cls, full_name="Aarav Sharma")
    make_student(db, cast.school, cls, full_name="Meera Singh")
    before = db.scalar(select(func.count(Student.id)))
    hm = cast.headers(Role.HEADMASTER)
    for text in INJECTIONS:
        for path, params in [
            ("/api/v1/students", {"search": text}),
            ("/api/v1/teachers", {"search": text}),
            ("/api/v1/students", {"status": text}),
            ("/api/v1/reports/defaulters", {"class_id": text}),
            ("/api/v1/audit-logs", {"entity_type": text}),
        ]:
            response = client.get(path, params=params, headers=hm)
            assert response.status_code in (200, 422), (path, text, response.text)
            assert "Traceback" not in response.text
            assert "psycopg" not in response.text.lower()
            assert "sql" not in response.json().get("error", {}).get("message", "").lower()
            if response.status_code == 200 and "search" in params:
                assert response.json()["total"] == 0, (path, text)
    assert db.scalar(select(func.count(Student.id))) == before

    # % and _ are literal: they don't turn into "match everything".
    everything = client.get("/api/v1/students", params={"search": "%"}, headers=hm).json()
    assert everything["total"] == 0
    one = client.get("/api/v1/students", params={"search": "eera"}, headers=hm).json()
    assert [s["full_name"] for s in one["items"]] == ["Meera Singh"]


def test_like_pattern_escaping() -> None:
    assert contains_pattern(" 50%_off ") == "%50\\%\\_off%"
    assert contains_pattern("a\\b") == "%a\\\\b%"
