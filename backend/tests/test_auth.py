"""Authentication (brief §7) — tracker AUTH-01/02/03/05/06/07."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import Settings
from app.main import create_app
from app.modules.users.models import RefreshToken, Role
from app.modules.users.router import REFRESH_COOKIE
from tests.factories import (
    DEFAULT_PASSWORD,
    DEFAULT_PIN,
    auth_headers,
    make_school,
    make_school_set,
    make_user,
)

LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"


def _login(client: TestClient, kind: str, phone: str, secret: str, **extra: str):  # type: ignore[no-untyped-def]
    return client.post(LOGIN, json={"kind": kind, "phone": phone, "secret": secret, **extra})


# ------------------------------------------------------------------ AUTH-01 / AUTH-05


def test_student_logs_in_with_mobile_and_pin(client: TestClient, db: Session) -> None:
    school = make_school(db)
    student = make_user(db, school, Role.STUDENT)

    response = _login(client, "student", student.phone, DEFAULT_PIN)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["user"]["role"] == "STUDENT"
    assert body["user"]["school"]["code"] == "SVS"
    assert REFRESH_COOKIE in response.cookies
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json()["id"] == str(student.id)


def test_wrong_pin_is_rejected_with_clear_message(client: TestClient, db: Session) -> None:
    student = make_user(db, make_school(db), Role.STUDENT)

    response = _login(client, "student", student.phone, "000111")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert "PIN" in response.json()["error"]["message"]


def test_unknown_phone_gets_the_same_error(client: TestClient, db: Session) -> None:
    make_school(db)
    response = _login(client, "student", "9999999999", DEFAULT_PIN)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_phone_is_normalised_and_validated(client: TestClient, db: Session) -> None:
    teacher = make_user(db, make_school(db), Role.TEACHER)
    ok = _login(client, "staff", f"+91 {teacher.phone[:5]} {teacher.phone[5:]}", DEFAULT_PASSWORD)
    assert ok.status_code == 200, ok.text

    bad = _login(client, "staff", "12345", DEFAULT_PASSWORD)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "VALIDATION_ERROR"


def test_teacher_and_headmaster_log_in_with_password(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    for user, role in ((cast.teacher, "TEACHER"), (cast.headmaster, "HEADMASTER")):
        response = _login(client, "staff", user.phone, DEFAULT_PASSWORD)
        assert response.status_code == 200, response.text
        assert response.json()["user"]["role"] == role


def test_student_kind_does_not_match_staff_accounts(client: TestClient, db: Session) -> None:
    teacher = make_user(db, make_school(db), Role.TEACHER)
    assert _login(client, "student", teacher.phone, DEFAULT_PASSWORD).status_code == 401


def test_same_phone_and_secret_in_two_schools_asks_for_school(
    client: TestClient, db: Session
) -> None:
    a, b = make_school(db, "AAA"), make_school(db, "BBB")
    make_user(db, a, Role.TEACHER, phone="9811111111")
    make_user(db, b, Role.TEACHER, phone="9811111111")

    first = _login(client, "staff", "9811111111", DEFAULT_PASSWORD)
    assert first.status_code == 200
    assert first.json()["status"] == "choose_school"
    assert {s["code"] for s in first.json()["schools"]} == {"AAA", "BBB"}

    second = _login(client, "staff", "9811111111", DEFAULT_PASSWORD, school_code="BBB")
    assert second.json()["status"] == "ok"
    assert second.json()["user"]["school"]["code"] == "BBB"


# ------------------------------------------------------------------ AUTH-02


def test_first_login_forces_secret_change(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    hm = make_user(db, cast.school, Role.HEADMASTER, must_change=True)
    token = _login(client, "staff", hm.phone, DEFAULT_PASSWORD).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/v1/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["must_change_secret"] is True

    blocked = client.get("/api/v1/teachers", headers=headers)
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "SECRET_CHANGE_REQUIRED"

    changed = client.post(
        "/api/v1/auth/change-secret",
        json={"current_secret": DEFAULT_PASSWORD, "new_secret": "N3w-secret-pass"},
        headers=headers,
    )
    assert changed.status_code == 200, changed.text
    new_headers = {"Authorization": f"Bearer {changed.json()['access_token']}"}
    assert client.get("/api/v1/teachers", headers=new_headers).status_code == 200
    assert _login(client, "staff", hm.phone, "N3w-secret-pass").status_code == 200
    assert _login(client, "staff", hm.phone, DEFAULT_PASSWORD).status_code == 401


def test_student_new_pin_rules(client: TestClient, db: Session) -> None:
    student = make_user(db, make_school(db), Role.STUDENT, must_change=True)
    headers = auth_headers(student)

    def change(new: str, current: str = DEFAULT_PIN) -> tuple[int, str]:
        r = client.post(
            "/api/v1/auth/change-secret",
            json={"current_secret": current, "new_secret": new},
            headers=headers,
        )
        return r.status_code, r.json().get("error", {}).get("code", "")

    assert change("12345") == (422, "PIN_INVALID")
    assert change("111111") == (422, "PIN_TOO_SIMPLE")
    assert change(DEFAULT_PIN) == (422, "SECRET_UNCHANGED")
    assert change("750284", current="999999") == (422, "CURRENT_SECRET_WRONG")
    assert change("750284")[0] == 200


# ------------------------------------------------------------------ AUTH-03


def test_five_wrong_attempts_lock_the_phone_for_15_minutes(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    teacher = make_user(db, make_school(db), Role.TEACHER)
    start = clock.utcnow()
    freeze_time(start)

    for _ in range(4):
        assert _login(client, "staff", teacher.phone, "wrong-pass").status_code == 401
    fifth = _login(client, "staff", teacher.phone, "wrong-pass")
    assert fifth.status_code == 423
    assert fifth.json()["error"]["code"] == "ACCOUNT_LOCKED"

    # The correct password is refused while locked.
    during = _login(client, "staff", teacher.phone, DEFAULT_PASSWORD)
    assert during.status_code == 423

    freeze_time(start + timedelta(minutes=14))
    assert _login(client, "staff", teacher.phone, DEFAULT_PASSWORD).status_code == 423

    freeze_time(start + timedelta(minutes=15, seconds=1))
    assert _login(client, "staff", teacher.phone, DEFAULT_PASSWORD).status_code == 200


def test_successful_login_resets_failure_count(client: TestClient, db: Session) -> None:
    teacher = make_user(db, make_school(db), Role.TEACHER)
    for _ in range(4):
        _login(client, "staff", teacher.phone, "wrong-pass")
    assert _login(client, "staff", teacher.phone, DEFAULT_PASSWORD).status_code == 200
    for _ in range(4):
        assert _login(client, "staff", teacher.phone, "wrong-pass").status_code == 401


def test_auth_endpoints_are_rate_limited_per_ip(db: Session) -> None:
    make_school(db)
    app = create_app(Settings(auth_rate_limit_per_minute=3))
    with TestClient(app) as limited:
        codes = [_login(limited, "staff", "9999999999", "x").status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]


# ------------------------------------------------------------------ AUTH-06


def test_expired_access_token_is_rejected(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    teacher = make_user(db, make_school(db), Role.TEACHER)
    now = clock.utcnow()
    freeze_time(now - timedelta(minutes=20))
    headers = auth_headers(teacher)  # issued 20 min ago, 15 min lifetime
    freeze_time(now)

    response = client.get("/api/v1/me", headers=headers)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TOKEN_EXPIRED"


def test_refresh_rotates_the_token_and_session_continues(client: TestClient, db: Session) -> None:
    teacher = make_user(db, make_school(db), Role.TEACHER)
    _login(client, "staff", teacher.phone, DEFAULT_PASSWORD)
    first_cookie = client.cookies.get(REFRESH_COOKIE)

    refreshed = client.post(REFRESH)

    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["user"]["id"] == str(teacher.id)
    assert client.cookies.get(REFRESH_COOKIE) != first_cookie
    headers = {"Authorization": f"Bearer {refreshed.json()['access_token']}"}
    assert client.get("/api/v1/me", headers=headers).status_code == 200


def test_reused_refresh_token_revokes_the_whole_family(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    teacher = make_user(db, make_school(db), Role.TEACHER)
    _login(client, "staff", teacher.phone, DEFAULT_PASSWORD)
    stolen = client.cookies.get(REFRESH_COOKIE)
    assert client.post(REFRESH).status_code == 200
    current = client.cookies.get(REFRESH_COOKIE)

    # Within a few seconds a replay looks like a second tab: refused, family kept.
    client.cookies.set(REFRESH_COOKIE, stolen, path="/api/v1/auth")
    race = client.post(REFRESH)
    assert race.status_code == 401
    assert race.json()["error"]["code"] == "REFRESH_RACE"

    # Later, the replay is theft: the whole family dies, including the current token.
    freeze_time(clock.utcnow() + timedelta(minutes=1))
    client.cookies.set(REFRESH_COOKIE, stolen, path="/api/v1/auth")
    reuse = client.post(REFRESH)
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "REFRESH_REUSED"

    client.cookies.set(REFRESH_COOKIE, current, path="/api/v1/auth")
    assert client.post(REFRESH).status_code == 401
    assert all(t.revoked_at is not None for t in db.scalars(select(RefreshToken)))


def test_logout_revokes_the_refresh_token(client: TestClient, db: Session) -> None:
    teacher = make_user(db, make_school(db), Role.TEACHER)
    _login(client, "staff", teacher.phone, DEFAULT_PASSWORD)
    cookie = client.cookies.get(REFRESH_COOKIE)

    assert client.post("/api/v1/auth/logout").status_code == 204

    client.cookies.set(REFRESH_COOKIE, cookie, path="/api/v1/auth")
    assert client.post(REFRESH).status_code == 401


def test_refresh_without_cookie_is_401(client: TestClient) -> None:
    response = client.post(REFRESH)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "REFRESH_MISSING"


# ------------------------------------------------------------------ AUTH-07


def test_deactivated_teacher_is_locked_out_immediately(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    _login(client, "staff", cast.teacher.phone, DEFAULT_PASSWORD)
    teacher_headers = auth_headers(cast.teacher)
    assert client.get("/api/v1/me", headers=teacher_headers).status_code == 200

    deactivate = client.patch(
        f"/api/v1/teachers/{cast.teacher.id}",
        json={"is_active": False},
        headers=cast.headers(Role.HEADMASTER),
    )
    assert deactivate.status_code == 200

    # Next request with the still-unexpired access token: 401.
    next_request = client.get("/api/v1/me", headers=teacher_headers)
    assert next_request.status_code == 401
    assert next_request.json()["error"]["code"] == "ACCOUNT_INACTIVE"
    # Refresh is dead too, and logging in again is refused.
    assert client.post(REFRESH).status_code == 401
    login = _login(client, "staff", cast.teacher.phone, DEFAULT_PASSWORD)
    assert login.status_code == 401
    assert login.json()["error"]["code"] == "ACCOUNT_INACTIVE"
