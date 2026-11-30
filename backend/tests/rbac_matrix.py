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
    # Feature flags to switch on first (for flags that default to off).
    flags: tuple[str, ...] = ()


# Endpoints with no user auth (or a different auth scheme), covered by their own tests.
PUBLIC: set[tuple[str, str]] = {
    ("GET", "/health"),
    ("GET", "/api/v1/health"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/intake/google-form/{school_code}"),  # HMAC-signed webhook
    ("POST", "/api/v1/internal/jobs/generate-dues"),  # X-Job-Token
    ("POST", "/api/v1/internal/jobs/keepalive"),  # X-Job-Token
    ("POST", "/api/v1/internal/jobs/drain-outbox"),  # X-Job-Token
    ("POST", "/api/v1/internal/jobs/monthly-attendance-notify"),  # X-Job-Token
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
    # ---- academics (M2)
    Rule("GET", "/api/v1/classes", STAFF),
    Rule("POST", "/api/v1/classes", HM, {}),
    Rule("PATCH", "/api/v1/classes/{class_id}", HM, {}),
    Rule("PUT", "/api/v1/classes/{class_id}/subjects", HM, {"subject_ids": []}),
    Rule("GET", "/api/v1/subjects", STAFF),
    Rule("POST", "/api/v1/subjects", HM, {}),
    Rule("PATCH", "/api/v1/subjects/{subject_id}", HM, {}),
    Rule("GET", "/api/v1/teacher-assignments", STAFF),
    Rule("POST", "/api/v1/teacher-assignments", HM, {}),
    Rule("PATCH", "/api/v1/teacher-assignments/{assignment_id}", HM, {"is_class_teacher": True}),
    Rule("DELETE", "/api/v1/teacher-assignments/{assignment_id}", HM),
    # ---- students (M2)
    Rule("GET", "/api/v1/students", STAFF),
    Rule("POST", "/api/v1/students", STAFF, {}),
    Rule("GET", "/api/v1/students/{student_id}", ALL),  # students: linked children only (404)
    Rule("PATCH", "/api/v1/students/{student_id}", STAFF, {}),
    Rule("POST", "/api/v1/students/{student_id}/activate", STAFF),
    Rule("POST", "/api/v1/students/{student_id}/subjects", HM, {"subject_ids": []}),
    Rule("POST", "/api/v1/students/{student_id}/leave", HM, {"leave_date": "2026-01-01"}),
    Rule("POST", "/api/v1/students/{student_id}/reset-pin", STAFF),
    Rule("POST", "/api/v1/auth/select-student", frozenset({S}), {"student_id": ID}),
    # ---- intake review (M2)
    Rule("GET", "/api/v1/intake", STAFF),
    Rule("GET", "/api/v1/intake/{submission_id}", STAFF),
    Rule("POST", "/api/v1/intake/{submission_id}/approve", STAFF, {}),
    Rule("POST", "/api/v1/intake/{submission_id}/reject", STAFF, {"reason": "dup"}),
    Rule("GET", "/api/v1/settings/intake", HM),
    Rule("POST", "/api/v1/settings/intake/rotate", HM),
    Rule("POST", "/api/v1/settings/logo", HM),
    Rule("DELETE", "/api/v1/settings/logo", HM),
    Rule("GET", "/api/v1/school/logo", ALL),
    # ---- fees, payments, invoices (M3)
    Rule("GET", "/api/v1/fee-items", HM),
    Rule("POST", "/api/v1/fee-items", HM, {}),
    Rule("POST", "/api/v1/fee-items/{item_id}/close", HM, {"effective_to_month": "2026-01-01"}),
    Rule("GET", "/api/v1/students/{student_id}/dues", ALL),  # students: linked only (404)
    Rule("PATCH", "/api/v1/dues/{due_id}/override", HM, {"final_amount_paise": 0, "reason": "abc"}),
    Rule("POST", "/api/v1/students/{student_id}/dues/generate-from-join", HM),
    Rule("POST", "/api/v1/students/{student_id}/payments", HM, {}),
    Rule("GET", "/api/v1/students/{student_id}/payments", ALL),
    Rule("POST", "/api/v1/payments/{payment_id}/void", HM, {"reason": "abc"}),
    Rule("GET", "/api/v1/invoices/{invoice_id}", ALL),
    Rule("GET", "/api/v1/invoices/{invoice_id}/link", ALL),
    Rule("POST", "/api/v1/invoices/{invoice_id}/regenerate", HM),
    # ---- notifications + push (M4)
    Rule("GET", "/api/v1/notifications", ALL),
    Rule("POST", "/api/v1/notifications/{notification_id}/read", ALL),
    Rule("POST", "/api/v1/notifications/read-all", ALL),
    Rule("GET", "/api/v1/push/config", ALL),
    Rule("POST", "/api/v1/push/subscribe", ALL, {"endpoint": "https://push.example/x", "keys": {}}),
    Rule("DELETE", "/api/v1/push/subscribe", ALL, {"endpoint": "https://push.example/x"}),
    # ---- notices (M4)
    Rule("POST", "/api/v1/notices", STAFF),
    Rule("GET", "/api/v1/notices", ALL),
    Rule("GET", "/api/v1/notices/{notice_id}", ALL),
    Rule("PATCH", "/api/v1/notices/{notice_id}", STAFF, {}),
    Rule("DELETE", "/api/v1/notices/{notice_id}", STAFF),
    Rule("POST", "/api/v1/notices/{notice_id}/read", frozenset({S}), {}),
    Rule("GET", "/api/v1/notices/{notice_id}/file-link", ALL),
    # ---- attendance (M5)
    Rule("GET", "/api/v1/attendance/students", STAFF),
    Rule("POST", "/api/v1/attendance/students/bulk", STAFF, {}),
    Rule("GET", "/api/v1/attendance/students/{student_id}/report", ALL),  # students: linked only
    Rule("POST", "/api/v1/attendance/teachers/check-in", frozenset({T})),
    Rule("GET", "/api/v1/attendance/teachers/me/today", STAFF),
    Rule("PATCH", "/api/v1/attendance/teachers/me/note", frozenset({T}), {}),
    Rule("PUT", "/api/v1/attendance/teachers/{teacher_id}/{day}", HM, {"status": "PRESENT"}),
    Rule("GET", "/api/v1/attendance/teachers", STAFF),
    Rule("GET", "/api/v1/holidays", ALL),
    Rule("POST", "/api/v1/holidays", HM, {}),
    Rule("DELETE", "/api/v1/holidays/{holiday_id}", HM),
    Rule("GET", "/api/v1/attendance/students/today", STAFF),
    # ---- payroll, reports, exports, UPI (M6)
    Rule("GET", "/api/v1/teacher-payments", STAFF),  # teachers: own only
    Rule("POST", "/api/v1/teacher-payments", HM, {}),
    Rule("GET", "/api/v1/teacher-payments/{payment_id}", STAFF),
    Rule("POST", "/api/v1/teacher-payments/{payment_id}/void", HM, {"reason": "test"}),
    Rule("GET", "/api/v1/reports/dashboard", HM),
    Rule("GET", "/api/v1/reports/class-fees", STAFF),
    Rule("GET", "/api/v1/reports/defaulters", STAFF),
    Rule("GET", "/api/v1/exports/defaulters.csv", HM),
    Rule("GET", "/api/v1/exports/students.csv", HM),
    Rule("GET", "/api/v1/exports/payments.csv", HM),
    Rule("GET", "/api/v1/exports/attendance.csv", HM),
    Rule("GET", "/api/v1/students/{student_id}/upi-intent", ALL, flags=("upi_pay_link",)),
    Rule(
        "POST",
        "/api/v1/students/{student_id}/payment-claims",
        frozenset({S}),
        {},
        flags=("upi_pay_link",),
    ),
    Rule("GET", "/api/v1/students/{student_id}/payment-claims", ALL, flags=("upi_pay_link",)),
    Rule("GET", "/api/v1/payment-claims", HM, flags=("upi_pay_link",)),
    Rule("POST", "/api/v1/payment-claims/{claim_id}/approve", HM, {}, flags=("upi_pay_link",)),
    Rule(
        "POST",
        "/api/v1/payment-claims/{claim_id}/reject",
        HM,
        {"reason": "test"},
        flags=("upi_pay_link",),
    ),
    # ---- privacy (M7)
    Rule("GET", "/api/v1/students/{student_id}/export", HM),
    Rule("POST", "/api/v1/students/{student_id}/anonymize", HM, {"confirm": True}),
]
