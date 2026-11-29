# API reference

> Status: M2. Each milestone adds its endpoints here. The planned surface
> is in [BRIEF.md §10](BRIEF.md). Interactive docs run at `http://localhost:8000/api/docs` (disabled in
> production).

## Conventions

| Topic | Rule | Since |
|---|---|---|
| Base path | Everything under `/api/v1`, except `GET /health` (Render liveness) | M0 |
| Origin | Browsers call `/api/*` on the frontend origin (Vercel rewrite, Vite proxy locally) | M0 |
| Errors | `{ "error": { "code": "…", "message": "…", "details": {…} } }`. 422 adds `details.fields[] = {loc, msg, type}`. 500 adds `details.request_id` | M1 |
| Auth | `Authorization: Bearer <access JWT>` (15 min) + httpOnly `vl_refresh` cookie (30 days, rotating) | M1 |
| Tenancy | `school_id` always comes from the authenticated user, never from the request | M1 |
| Cross-tenant / unlinked access | 404, not 403, so existence isn't leaked | M1 |
| Money | Integer paise in JSON (`amount_paise`) | M3 (planned) |
| Pagination | `?page=1&limit=50` (limit ≤ 100) → `{items, page, limit, total}` | M1 |
| Request id | Every response has `X-Request-ID` (echoes a valid incoming one) | M1 |
| Rate limit | `/auth/*`: 30 requests/min per IP and path → 429 `RATE_LIMITED` | M1 |
| Idempotency | `Idempotency-Key` header on payment creation | M3 (planned) |

## Endpoints

### `GET /health`: liveness

Used by Render's health check. Never touches the database.

```http
200 OK
{"status": "ok", "version": "0.1.0"}
```

### `GET /api/v1/health`: readiness

Pings the database. The frontend polls it to show the "waking up server" state.

```http
200 OK
{"status": "ok", "version": "0.1.0", "database": "ok"}

503 Service Unavailable
{"status": "degraded", "version": "0.1.0", "database": "unreachable"}
```

Tests: `backend/tests/test_health.py`.

## Auth (M1)

| Method & path | Who | Notes |
|---|---|---|
| `POST /auth/login` | public | `{kind: "student"\|"staff", phone, secret, school_code?}` → `{status:"ok", access_token, expires_in, user}` + refresh cookie, or `{status:"choose_school", schools}`. Errors: 401 `INVALID_CREDENTIALS` / `ACCOUNT_INACTIVE`, 423 `ACCOUNT_LOCKED` (5 failures → 15 min), 422 |
| `POST /auth/refresh` | cookie | Rotates the refresh cookie and returns a new access token + `user`. 401 `REFRESH_MISSING` / `REFRESH_INVALID` / `REFRESH_EXPIRED` / `REFRESH_REUSED` (family revoked) / `REFRESH_RACE` (retry once) |
| `POST /auth/logout` | cookie | Revokes the refresh family, clears the cookie. 204 |
| `POST /auth/change-secret` | any signed-in user | `{current_secret, new_secret}`. Students: 6-digit PIN, not trivial. Staff: ≥ 8 chars. Returns a fresh token pair. 422 `CURRENT_SECRET_WRONG` / `PIN_INVALID` / `PIN_TOO_SIMPLE` / `PASSWORD_TOO_SHORT` / `SECRET_UNCHANGED` |
| `GET /me` | any signed-in user | Profile, school, feature flags, linked students (M2). Works even when `must_change_secret` is true |

While `must_change_secret` is true, every other endpoint returns 403 `SECRET_CHANGE_REQUIRED`.

## School configuration (M1)

| Method & path | Who | Notes |
|---|---|---|
| `GET /settings` · `PATCH /settings` | HM | Validated settings (brief §4). PATCH takes any subset. Audited (before/after diff) |
| `GET /feature-flags` | all roles | `{attendance_students, attendance_teachers, notices, payroll, upi_pay_link, google_form_intake}` |
| `PATCH /feature-flags` | HM | `{flags: {key: bool}}`. Disabled features → 403 `FEATURE_DISABLED` on their endpoints |
| `GET /sessions` | all roles | Academic sessions, newest first |
| `POST /sessions` | HM | `{name: "2027-28", start_date, end_date, make_current?}`. 409 on duplicate name |
| `POST /sessions/{id}/make-current` | HM | Exactly one current session per school |

## Teachers (M1, HM only)

| Method & path | Notes |
|---|---|
| `GET /teachers?search=&active=&page=&limit=` | Paginated list |
| `POST /teachers` | `{full_name, phone, password?}` → teacher + `temporary_password` (shown once). 409 `PHONE_TAKEN` |
| `GET /teachers/{id}` · `PATCH /teachers/{id}` | PATCH `{full_name?, phone?, is_active?}`. Deactivating revokes sessions at once |
| `POST /teachers/{id}/reset-password` | New one-time password. The old one stops working, sessions are revoked |

## Audit log (M1, HM only)

`GET /audit-logs?entity_type=&entity_id=&actor_user_id=&action=&page=&limit=` → newest first. No
write endpoints exist, and a DB trigger blocks UPDATE/DELETE.

## Academics (M2)

| Method & path | Who | Notes |
|---|---|---|
| `GET /classes?session_id=&mine=` | staff | Classes of a session (default: current) with subjects and active student counts. `mine=true`: the teacher's assigned classes |
| `POST /classes` · `PATCH /classes/{id}` | HM | `{name, section?, display_order?}`. Unique per session (NULL section counts as a value). 409 `CLASS_EXISTS` |
| `PUT /classes/{id}/subjects` | HM | `{subject_ids}` replaces the subjects offered in the class |
| `GET /subjects` · `POST /subjects` · `PATCH /subjects/{id}` | staff / HM | `{name, code}`. Code is upper-cased and unique per school |
| `GET /teacher-assignments?teacher_id=&class_id=` | staff | Teachers only get their own |
| `POST /teacher-assignments` · `PATCH …/{id}` · `DELETE …/{id}` | HM | `{teacher_user_id, class_id, subject_id?, is_class_teacher}`. The subject must be offered in the class |

## Students (M2)

| Method & path | Who | Notes |
|---|---|---|
| `GET /students?class_id=&status=&search=&added_by=&page=&limit=` | staff | Current session. Each item has `created_by_name` ("Added by") |
| `POST /students` | staff | In-app add: student fields + `consent_confirmed` (required) + `activate` (false = draft). Returns `{student, login_phone, one_time_pin, login_existing}`. The PIN is shown once and only for a new family login |
| `GET /students/{id}` | staff; student login: linked children only (else 404) | Profile with current subjects |
| `PATCH /students/{id}` | staff | Teachers: name/phones of ACTIVE students, or every field of their own drafts. HM: everything. 403 `FIELD_NOT_EDITABLE`. Changing `father_phone` may return a new one-time PIN |
| `POST /students/{id}/activate` | staff (HM or the draft's creator) | Draft → ACTIVE: roll number, login, PIN |
| `POST /students/{id}/subjects` | HM | `{subject_ids}`, effective next month |
| `POST /students/{id}/leave` | HM | `{leave_date}` → LEFT. Subjects close at the leave month |
| `POST /students/{id}/reset-pin` | staff | New one-time PIN for the family login (all siblings use it) |
| `POST /auth/select-student` | student login | `{student_id}`. Confirms the child is linked (404 otherwise) |

## Google Form intake (M2)

| Method & path | Who | Notes |
|---|---|---|
| `POST /intake/google-form/{school_code}` | Apps Script (HMAC) | Headers `X-Timestamp` (unix seconds) and `X-Signature` = hex HMAC-SHA256(secret, `"{ts}.{body}"`). Body `{external_id, submitted_at, fields: {student_name, father_name, student_phone, father_phone, class, subjects, join_date, address, dob, consent}, raw}`. 201 created, or 200 for an already-received `external_id`. 401 `SIGNATURE_MISSING` / `SIGNATURE_INVALID` / `TIMESTAMP_STALE`, 403 `FEATURE_DISABLED`, 404 unknown school |
| `GET /intake?status=` · `GET /intake/{id}` | staff | Normalised fields, `validation_errors[]`, `duplicate_student_ids[]`, suggested class/subject ids |
| `POST /intake/{id}/approve` | staff | Corrected student fields (+ `consent_confirmed` if the form lacked consent). Creates the student (`source=GOOGLE_FORM`, created_by = reviewer). 409 `ALREADY_REVIEWED`, 422 `CONSENT_REQUIRED` |
| `POST /intake/{id}/reject` | staff | `{reason}` (3–300 chars) |
| `GET /settings/intake` · `POST /settings/intake/rotate` | HM | Webhook path + secret for the Apps Script. Rotating takes effect immediately |

All intake endpoints except the webhook return 403 `FEATURE_DISABLED` when `google_form_intake` is off.
