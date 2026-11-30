# API reference

> Status: M7 (complete). Each milestone adds its endpoints here. The planned surface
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
| Money | Integer paise in JSON (`…_paise`); the UI shows ₹ with Indian grouping | M3 |
| Pagination | `?page=1&limit=50` (limit ≤ 100) → `{items, page, limit, total}` | M1 |
| Request id | Every response has `X-Request-ID` (echoes a valid incoming one) | M1 |
| Rate limit | `/auth/*`: 30 requests/min per IP and path → 429 `RATE_LIMITED` | M1 |
| Idempotency | `Idempotency-Key` header on payment creation (required) | M3 |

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
| `GET /me` | any signed-in user | Profile, school, `school_logo` (logo version token or null), feature flags, linked students (M2). Works even when `must_change_secret` is true |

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

## Fees (M3)

| Method & path | Who | Notes |
|---|---|---|
| `GET /fee-items?class_id=&include_closed=` | HM | Active items (ended ones with `include_closed=true`) |
| `POST /fee-items` | HM | `{class_id, scope: CLASS\|SUBJECT, subject_id?, name?, monthly_amount_paise, effective_from_month (1st of month), replaces_id?}`. `replaces_id` changes an amount: the old item closes the month before. 409 `FEE_ITEM_OVERLAP` (`details.existing_name`) when the same subject, or a class-wide item with the same name, is already active then. Several class-wide items with different names may coexist and add up |
| `POST /fee-items/{id}/close` | HM | `{effective_to_month}`: stop charging after that month |
| `GET /students/{id}/dues` | staff; student login (linked) | `{dues[] (newest first, with lines), total_pending_paise, credit_paise, missing_months[]}`. Generates the current month if missing |
| `PATCH /dues/{id}/override` | HM | `{final_amount_paise, reason}`. Audited. 422 `OVERRIDE_BELOW_PAID` |
| `POST /students/{id}/dues/generate-from-join` | HM | Explicit backfill of months since joining (FEE-10) |

## Payments & invoices (M3)

| Method & path | Who | Notes |
|---|---|---|
| `POST /students/{id}/payments` | HM | Header `Idempotency-Key` (required). `{amount_paise > 0, paid_on (≤ today IST), mode: CASH\|UPI\|OTHER, reference?, note?, months?: ["YYYY-MM"], confirm_large_amount?}`. 201, or 200 for a replayed key. 422 `PAID_ON_FUTURE` / `MONTH_NOT_PAYABLE` / `CONFIRMATION_REQUIRED` (amount > 10× pending; `details.pending_paise`) / `IDEMPOTENCY_KEY_REQUIRED`. The response includes allocations and `invoice {id, invoice_no, pdf_ready}` |
| `GET /students/{id}/payments` | staff; student login (linked) | Newest first, with allocations and invoice |
| `POST /payments/{id}/void` | HM | `{reason}`. Reopens the dues, voids the invoice (the PDF is re-rendered with a VOID watermark), and the number is not reused. 409 `ALREADY_VOID` |
| `GET /invoices/{id}` | staff; student login (linked) | Metadata and `pdf_ready` |
| `GET /invoices/{id}/link?download=` | staff; student login (linked) | `{url, expires_in: 300, file_name}`, a presigned URL for inline view or attachment. 409 `PDF_PENDING` |
| `POST /invoices/{id}/regenerate` | HM | Re-render now |
| `POST /settings/logo` | HM | multipart `file`: PNG/JPEG ≤ 1 MB (the app shrinks photos to 512 px first). Each upload gets a new storage key |
| `DELETE /settings/logo` | HM | Removes the logo (app header falls back to the VidyaLedger logo; invoices print without one) |
| `GET /school/logo?v=` | any signed-in user | The logo image for the app header. `v` = `/me` `school_logo`; a matching `v` is cacheable for a year. 404 when none |

## Internal jobs (M3, `X-Job-Token`)

| Method & path | Notes |
|---|---|
| `POST /internal/jobs/generate-dues?month=YYYY-MM` | Default: current IST month. Idempotent, all active schools. 422 for a future month |
| `POST /internal/jobs/keepalive` | DB ping (keeps Supabase awake) + retries invoices whose PDF is pending |
| `POST /internal/jobs/monthly-attendance-notify?month=YYYY-MM` | Default: last month. "Report ready" notification per family, once per school per month (`job_runs`) |

## Notifications & push (M4)

| Method & path | Who | Notes |
|---|---|---|
| `GET /notifications?unread_only=&page=&limit=` | any user | Own inbox, newest first, with `unread` count |
| `POST /notifications/{id}/read` · `POST /notifications/read-all` | any user | Own items only (404 otherwise) |
| `GET /push/config` | any user | `{enabled, public_key}` (VAPID application server key) |
| `POST /push/subscribe` | any user | Body = `PushSubscription.toJSON()` (`endpoint` must be https). Upserts by endpoint |
| `DELETE /push/subscribe` | any user | `{endpoint}`. Called on logout |
| `POST /internal/jobs/drain-outbox` | `X-Job-Token` | Sends queued push copies |

## Notices (M4, feature flag `notices`)

| Method & path | Who | Notes |
|---|---|---|
| `POST /notices` | staff | **multipart**: `type` (ASSIGNMENT\|NOTICE\|STUDY_MATERIAL), `title`, `body?`, `link_url?` (https), `audience` (CLASS\|STUDENTS\|ALL_SCHOOL), `class_ids[]`, `student_ids[]`, `due_date?`, `file?` (PDF/JPG/PNG/DOCX ≤ 10 MB, magic-byte checked). 403 `NOT_YOUR_CLASS` / `AUDIENCE_NOT_ALLOWED`, 422 `FILE_TOO_LARGE` / `FILE_TYPE_NOT_ALLOWED`. Recipients = ACTIVE students at send time. Notifies each family once |
| `GET /notices?student_id=` | all | Students: feed for their child, with `read_at` and `unread`. Teachers: own posts. HM: all. Staff items carry `read_count` / `recipient_count` |
| `GET /notices/{id}` | all (visibility rules, else 404) | Staff view includes `targets` and read counts |
| `PATCH /notices/{id}` | author or HM | `{title?, body?, link_url?, due_date?, notify_again?}` |
| `DELETE /notices/{id}` | author or HM | Soft delete |
| `POST /notices/{id}/read` | student login | `{student_id?}` (default: every linked child who received it) |
| `GET /notices/{id}/file-link?download=` | all (visibility rules) | 5-minute signed URL |

## Student attendance (M5, feature flag `attendance_students`)

| Method & path | Who | Notes |
|---|---|---|
| `GET /attendance/students?class_id=&date=` | staff (teacher: own classes) | Roster: students on the roll that day (joined, not left) with saved `status`, plus `off_reason` (holiday / weekly off) and `editable` |
| `POST /attendance/students/bulk` | staff (teacher: own classes) | `{class_id, date, entries:[{student_id, status}], override_holiday?}` with status PRESENT\|ABSENT\|LEAVE\|HALF_DAY → `{created, changed, unchanged}`. Upsert per (student, date), so re-saving never duplicates. Saves for one class are serialised. 422 `FUTURE_DATE` / `HOLIDAY` (HM may override) / `STUDENT_NOT_IN_CLASS`, 403 `NOT_YOUR_CLASS` / `EDIT_WINDOW_CLOSED` (teachers: today − `student_attendance_edit_days`). Every change is audited |
| `GET /attendance/students/{id}/report?month=YYYY-MM&format=json\|pdf` | staff, or the student's own login | Day grid + summary `{working_days, present, absent, leave, half_day, not_marked, percentage}`. Working days exclude holidays/weekly offs and days before joining, after leaving or after today. % = (present + 0.5 × half day) / working days. `format=pdf` → A5 PDF |

## Teacher attendance (M5, feature flag `attendance_teachers`)

| Method & path | Who | Notes |
|---|---|---|
| `POST /attendance/teachers/check-in` | teacher | Today (IST) with server time. 201 first time, 200 `already_marked: true` after. Any client date is ignored |
| `GET /attendance/teachers/me/today` | teacher | Today's row or `null` |
| `PATCH /attendance/teachers/me/note` | teacher | `{note, date?}`. `date` must be inside `teacher_attendance_edit_days` (403 otherwise) |
| `PUT /attendance/teachers/{teacher_id}/{date}` | HM | `{status, note?}`. Saved with `source: HEADMASTER`, audited |
| `GET /attendance/teachers?month=&teacher_id=` | HM: all/one, teacher: own | Per day `status`, `source`, `check_in_at`, `note`, `off`. Days with no row count as `not_marked` |

## Holidays (M5)

| Method & path | Who | Notes |
|---|---|---|
| `GET /holidays?year=` | any user | Default: current year |
| `POST /holidays` | HM | `{date, name}`. 409 when the date already has one |
| `DELETE /holidays/{id}` | HM | |

Also M5/M6: `GET /attendance/students/today` (staff) lists my classes (HM: all) with
`students` on roll and how many are `marked` today, plus today's `off_reason`.

## Teacher payments (M6, feature flag `payroll`)

| Method & path | Who | Notes |
|---|---|---|
| `GET /teacher-payments?teacher_id=&year=&page=&limit=` | HM: all/one, teacher: own only | Newest first. Adds `months[]` (`{month, total_paise, count}` over ACTIVE rows for the same filter) and `total_paise`. A teacher asking for another `teacher_id` gets 404 (PAYT-02) |
| `POST /teacher-payments` | HM | `{teacher_id, for_month: "YYYY-MM", amount_paise, paid_on, mode, note?}`. Several per month allowed (advance + balance). 422 `PAID_ON_FUTURE`, 404 when the id isn't a teacher. Notifies the teacher. Audited |
| `GET /teacher-payments/{id}` | HM, or the teacher it belongs to | Otherwise 404 |
| `POST /teacher-payments/{id}/void` | HM | `{reason}` (3-300 chars). 409 `ALREADY_VOID`. Void rows stay listed and drop out of totals |

## Reports (M6)

| Method & path | Who | Notes |
|---|---|---|
| `GET /reports/dashboard?defaulter_months=1` | HM | Generates this month's dues first if missing. `fees{billed, collected (paid against this month's dues), pending (this month still open), received (cash in this month, any month's dues), outstanding (all open dues)}`, `defaulters` count, `attendance_today` (null if flag off), `teachers_today` (null if flag off), `pending_claims` (null if UPI flag off) |
| `GET /reports/class-fees?class_id=&month=&status=&added_by=&page=&limit=` | staff (teachers read-only) | Students on the class roll that month (ACTIVE, or LEFT after the month began). Per row: `status` PAID\|PARTIAL\|DUE\|WAIVED\|NONE (no due that month), amount, paid, balance, `total_pending_paise` (all months), `added_by_name`. `summary` covers the whole class (filters only narrow the list). `added_by_options[]` for the filter |
| `GET /reports/defaulters?older_than_months=1&class_id=&page=&limit=` | staff | Students whose oldest DUE/PARTIAL month is at least N months before the current month. Biggest balance first. Includes the father's phone so staff can call |

## CSV exports (M6, HM only)

UTF-8 with BOM (Excel shows Hindi names correctly). Amounts are plain rupees (`1234.50`). Cells
that start with `= + - @` are prefixed with `'` (CSV injection guard), except plain numbers.

| Method & path | Notes |
|---|---|
| `GET /exports/students.csv?status=&class_id=` | Class, roll, names, phones, DOB, address, status, join/leave dates, source, added by, consent time |
| `GET /exports/payments.csv?from=&to=` | Default: this month so far. Max one year (422 `INVALID_RANGE`). Includes invoice number, mode, reference, void reason, recorded by, note |
| `GET /exports/attendance.csv?month=&class_id=` | Register layout: a column per day (P/A/L/H, `off`), then the month's totals and %. Flag `attendance_students` |
| `GET /exports/defaulters.csv?older_than_months=&class_id=` | Same rows as the defaulters list, all pages |

## UPI pay link and payment claims (M6, feature flag `upi_pay_link`, off by default)

| Method & path | Who | Notes |
|---|---|---|
| `GET /students/{id}/upi-intent?month=` | linked family, staff | `{uri, vpa, payee_name, amount_paise, note, month}`. `uri` = `upi://pay?pa=&pn=&am=&cu=INR&tn=` for one month's balance or everything pending (no month). `tn` looks like `6-A-R12-2026-07`. 409 `UPI_NOT_CONFIGURED` (no UPI ID in settings), 422 `NOTHING_TO_PAY` |
| `POST /students/{id}/payment-claims` | student login (linked) | `{amount_paise, reference (UTR, 6-40 letters/digits, spaces ignored), paid_on, months[]?, note?}` → PENDING. 409 `DUPLICATE_REFERENCE` when the UTR is on a live claim or an active payment. Notifies the HM(s) |
| `GET /students/{id}/payment-claims` | linked family, staff | Latest 50 |
| `GET /payment-claims?status=&page=&limit=` | HM | |
| `POST /payment-claims/{id}/approve` | HM | `{amount_paise?, months?}` (default: the claimed values; `months: []` = oldest first). Records a normal UPI payment (Idempotency-Key `claim:<id>`) with invoice and family notification, in the same transaction as the claim decision. 409 `CLAIM_DECIDED` |
| `POST /payment-claims/{id}/reject` | HM | `{reason}`. The family is notified with the reason; the same UTR may be claimed again |

## Privacy / DPDP (M7, HM only)

| Method & path | Notes |
|---|---|
| `GET /students/{id}/export` | JSON file with everything held about the student: profile and consent time, linked logins, subject history, dues with lines, payments with allocations and invoice numbers, UPI claims, attendance, notices received (with read time) |
| `POST /students/{id}/anonymize` | `{confirm: true}`. LEFT students only (409 `STUDENT_NOT_LEFT`, `ALREADY_ANONYMIZED`). Name → `Former student #<id>`, parent → `Former parent`, phones/address/DOB removed, intake payload wiped. Family login: switched off and scrubbed (phone replaced, sessions revoked, push subscriptions and inbox deleted) unless a sibling still uses it, in which case only the link goes. Dues, payments, invoices and attendance stay; invoice PDFs are re-rendered. Audited without personal data |

## Security headers (M7)

Every API response carries `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'…`
(except the non-production `/api/docs`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`, `Cross-Origin-Opener-Policy: same-origin`, `Permissions-Policy`, and
`Cache-Control: no-store` unless the route sets its own. Production adds HSTS. CORS allows only
`CORS_ORIGINS` (with credentials). The web app's own CSP is in `frontend/vercel.json`.
