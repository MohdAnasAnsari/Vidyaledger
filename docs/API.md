# API reference

> Status: M1. Each milestone adds its endpoints here. The planned surface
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
