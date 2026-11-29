# Build Brief — School Fees & Academics App (codename: `vidyaledger`)

> **Audience:** Claude Code, working in a fresh, empty Git repository.
> **Owner:** a backend engineer (4+ yrs). He reviews every milestone before the next one starts.
> **Read this whole file before writing any code.** If anything here is ambiguous, contradictory, or impossible on the chosen stack, **stop and ask** — do not guess. Record every decision you make in `docs/DECISIONS.md`.

---

## 0. How you must work (rules for Claude Code)

1. **One milestone at a time** (see §14). At the end of each milestone: run all tests, update docs, commit, print a short summary (what was built, what is left, any open question), then **stop and wait** for approval.
2. **Do not add features that are not in this brief.** If you think something is missing, list it under "Suggestions" in your milestone summary instead of building it.
3. **Tests ship with the feature.** No endpoint is done without API tests for: happy path, permission denial (403), cross-school / cross-student access (IDOR — Insecure Direct Object Reference), and validation errors (422).
4. Small, focused commits using Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`).
5. **Never commit secrets.** Everything sensitive comes from environment variables; keep `.env.example` up to date.
6. Money is **always integer paise** (`BIGINT`). Never floats. Display as ₹ with 2 decimals.
7. All business dates/times are in **`Asia/Kolkata`**. Store timestamps as `timestamptz` (UTC); convert at the edges.
8. **Nothing financial is ever hard-deleted.** Payments/invoices are voided with a reason; other entities are soft-deleted (`deleted_at`).
9. Every create/update/delete/void writes an **audit log** row (actor, action, entity, before, after, timestamp).
10. Prefer boring, well-known libraries. Pin versions. No paid services.

---

## 1. Product summary

A mobile-first app for a single school today, designed as a **multi-tenant SaaS foundation** so it can be sold to other schools with small, configuration-driven changes.

It tracks:
- **Students** (entry via Google Form or in-app), subject-wise and class-wise **monthly fees**, **cash payments**, **invoices (PDF)**.
- **Student attendance** and **teacher attendance**, with monthly reports.
- **Assignments / notices / files** pushed from teachers to a class or to individual students, inside the app.
- **Teacher payments (salary records)** entered by the Headmaster.
- **In-app notifications + Web Push**. **No WhatsApp, no SMS, no paid messaging** (decided).

### Roles
| Role | Who | Login |
|---|---|---|
| `STUDENT` | Student / parent (shared device is normal) | Mobile number + 6-digit PIN |
| `TEACHER` | Teacher | Mobile number + password |
| `HEADMASTER` | Headmaster (school admin) | Mobile number + password |
| `PLATFORM_ADMIN` | The developer (onboards schools) | CLI script only; no UI in MVP |

---

## 2. Tech stack (decided — do not change without asking)

| Layer | Choice | Notes |
|---|---|---|
| Frontend | **React 18 + Vite + TypeScript**, built as a **PWA** (Progressive Web App) via `vite-plugin-pwa` | One codebase for Android, iPhone (Safari "Add to Home Screen") and desktop. Mobile-first. |
| UI | Tailwind CSS, a small headless component set (Radix UI primitives) | Must work at **360 px** width; touch targets ≥ 44 px. |
| Data fetching | TanStack Query, React Router, Zod for client validation, react-hook-form | |
| i18n | `i18next`, English + Hindi resource files from day one (Hindi strings can be filled later) | |
| Native wrap (later, not MVP) | Capacitor | Keep the web app compatible (no browser-only hacks that block Capacitor). |
| Backend | **Python 3.12 + FastAPI**, SQLAlchemy 2.0 (typed ORM), Alembic, Pydantic v2 | Modular monolith (see §4). |
| DB | **PostgreSQL** (production: Supabase free tier as plain managed Postgres) | Use Supabase only as Postgres + S3-compatible storage. **Do not** use Supabase Auth or RLS — authorization lives in the API so the app stays portable. |
| File storage | Supabase Storage via its **S3-compatible API** (`boto3`) behind a `StorageService` interface | Swappable to Cloudflare R2 / AWS S3 by config. |
| PDF | **WeasyPrint** + Jinja2 HTML templates, font **Noto Sans + Noto Sans Devanagari** bundled in repo | Hindi names must render correctly. |
| Push | **Web Push (VAPID)** via `pywebpush` | Works on Android Chrome and iOS 16.4+ home-screen PWAs. In-app inbox is the source of truth; push is best-effort. |
| Scheduled jobs | **GitHub Actions cron** calling authenticated internal endpoints | Free; no always-on worker. All jobs **idempotent**. |
| Hosting | Frontend: **Vercel** (or Cloudflare Pages). Backend: **Render free web service** (Docker). | Vercel rewrites `/api/*` → Render so the browser sees one origin (no CORS, first-party cookies). |
| Local dev | `docker compose` (Postgres + MinIO as S3 stand-in + API + web) | `make dev`, `make test`, `make seed`. |
| Testing | `pytest` + `httpx` (API), Postgres in Docker for tests; **Playwright** E2E with **Chromium and WebKit** (WebKit ≈ iPhone Safari engine) | |
| Lint/format | Backend: `ruff`, `mypy` (strict on `app/`). Frontend: ESLint, Prettier, `tsc --noEmit`. | CI fails on any error. |

**Free-tier realities to design for:**
- Render free spins down after ~15 min idle; first request takes ~1 min. → Frontend shows a friendly "Waking up server…" state with retry; never a blank crash.
- Supabase free: ~500 MB DB, ~1 GB storage, project pauses after ~1 week of inactivity. → GitHub Actions daily job hits the API (keeps it active); file size limits (§9); attendance reports are **generated on demand, not stored**.

---

## 3. Repository layout

```
/backend
  app/
    core/            # config, db session, security, errors, audit, tenancy, pagination
    modules/
      schools/       # school, settings, feature flags, academic sessions
      users/         # users, auth, roles, PIN/password, sessions
      academics/     # classes, sections, subjects, teacher↔class assignment
      students/      # students, guardians, subjects taken, intake (google form)
      fees/          # fee items, dues generation, overrides
      payments/      # payments, allocation, credit balance, voids
      invoices/      # numbering, PDF rendering, signed links
      attendance/    # student + teacher attendance, holidays, reports
      notices/       # assignments/notices/files + recipients + read state
      payroll/       # teacher payment records
      notifications/ # inbox + web push subscriptions + dispatch
      reports/       # dashboards, defaulters, exports
      jobs/          # internal job endpoints (cron targets)
    templates/pdf/   # invoice.html, attendance_report.html
    fonts/
  migrations/        # alembic
  tests/
  scripts/           # create_school.py, seed_demo.py
/frontend
  src/
    app/ (routes, layout, auth guard)
    features/<module>/  (pages, components, api hooks)
    lib/ (api client, i18n, pwa, push)
  public/ (manifest icons)
  e2e/ (playwright)
/integrations
  google-apps-script/Code.gs   # form → webhook
/.github/workflows             # ci.yml, cron-jobs.yml
/docs
  ARCHITECTURE.md  DECISIONS.md  API.md  DEPLOYMENT.md
  TESTING_CHECKLIST.md  ONBOARD_NEW_SCHOOL.md
docker-compose.yml  Makefile  .env.example  README.md
```

Each backend module = `models.py`, `schemas.py`, `service.py` (business rules), `router.py` (thin), `permissions.py`, `tests/`. **Routers never contain business logic.** Modules talk to each other only through service functions, never by importing another module's models into a router.

---

## 4. Multi-tenancy & extensibility (SaaS foundation)

- Every tenant-owned table has `school_id UUID NOT NULL` + index. Every query is scoped by `school_id` from the **authenticated user**, never from the request body/URL.
- A shared helper (`TenantScopedRepository` or a required dependency) makes it hard to forget the filter. Add a test that fails if any tenant table query runs without `school_id`.
- `school_settings` (JSONB, validated by a Pydantic model): school name, address, logo path, phone, UPI VPA, receipt prefix, academic session start month (default April), weekly off days (default `["SUN"]`), teacher attendance edit window, student attendance edit window (days), max upload MB, timezone.
- `feature_flags` per school: `attendance_students`, `attendance_teachers`, `notices`, `payroll`, `upi_pay_link`, `google_form_intake`. UI hides and API rejects (403 `FEATURE_DISABLED`) disabled features.
- `scripts/create_school.py` (PLATFORM_ADMIN) creates a school + first Headmaster + default settings. Document it in `docs/ONBOARD_NEW_SCHOOL.md`.
- Extension points to keep open (do **not** build now): online payment gateway (`payments.mode` enum already includes `UPI`, `ONLINE`), SMS/WhatsApp notification channel (`notifications` uses a `Channel` interface), exams/results module, student promotion tool, concessions/scholarships.

---

## 5. Data model (PostgreSQL)

All tables: `id UUID PK`, `created_at`, `updated_at`, `created_by` (user id, nullable for system), `updated_by`, `deleted_at` (where soft-delete applies). Tenant tables include `school_id`.

**Schools & config**
- `schools(name, code UNIQUE, status)`
- `school_settings(school_id UNIQUE, settings JSONB)`
- `feature_flags(school_id, key, enabled)` UNIQUE(school_id, key)
- `academic_sessions(school_id, name "2026-27", start_date, end_date, is_current)` — exactly one current per school (partial unique index).

**Users & auth**
- `users(school_id, role, full_name, phone, password_hash NULL, pin_hash NULL, must_change_secret BOOL, is_active, last_login_at, failed_attempts, locked_until)` UNIQUE(school_id, phone, role)
- `refresh_tokens(user_id, token_hash, expires_at, revoked_at, user_agent, ip)`
- One phone may map to **several STUDENT records** (siblings). Model: a `student_login` user per phone, linked to many students via `student_user_links(user_id, student_id)`.

**Academics**
- `classes(school_id, session_id, name "6", section "A" NULL, display_order)` UNIQUE(school_id, session_id, name, section)
- `subjects(school_id, name, code)` UNIQUE(school_id, code)
- `class_subjects(class_id, subject_id)` — subjects offered in a class.
- `teacher_class_assignments(teacher_user_id, class_id, subject_id NULL, is_class_teacher BOOL)`

**Students**
- `students(school_id, session_id, class_id, roll_no, full_name, father_name, student_phone, father_phone, address NULL, dob NULL, join_date, leave_date NULL, status ENUM(PENDING, ACTIVE, LEFT), source ENUM(GOOGLE_FORM, APP), consent_given_at, created_by, approved_by, approved_at)`
  - UNIQUE(school_id, session_id, class_id, roll_no) where roll_no not null.
- `student_subjects(student_id, subject_id, from_month DATE, to_month DATE NULL)` — month = first day of month.
- `intake_submissions(school_id, external_id UNIQUE per school, raw_payload JSONB, normalized JSONB, status ENUM(PENDING, APPROVED, REJECTED, DUPLICATE), reviewed_by, reviewed_at, reject_reason, student_id NULL)`

**Fees**
- `fee_items(school_id, session_id, class_id, scope ENUM(CLASS, SUBJECT), subject_id NULL, name, monthly_amount_paise, effective_from_month, effective_to_month NULL, is_active)`
  - `CLASS` scope → charged to **every** student of that class (e.g., tuition/base fee).
  - `SUBJECT` scope → charged only to students who take that subject in that class.
  - Changing an amount = close the old row (`effective_to_month`) + insert a new row with a new `effective_from_month`. Never update an amount in place.
- `fee_dues(school_id, student_id, month DATE, computed_amount_paise, final_amount_paise, override_reason NULL, overridden_by NULL, overridden_at NULL, paid_amount_paise, status ENUM(DUE, PARTIAL, PAID, WAIVED, VOID))` UNIQUE(student_id, month)
- `fee_due_lines(fee_due_id, fee_item_id, description, amount_paise)` — snapshot of how `computed_amount` was built (shown on invoice).
- `student_credit(student_id UNIQUE, balance_paise)` — advance/extra payments.

**Payments & invoices**
- `payments(school_id, student_id, amount_paise, mode ENUM(CASH, UPI, ONLINE, OTHER), paid_on DATE, reference NULL, note NULL, recorded_by, status ENUM(ACTIVE, VOID), void_reason, voided_by, voided_at)`
- `payment_allocations(payment_id, fee_due_id, amount_paise)`
- `invoice_counters(school_id, financial_year "2026-27", last_number)` — row-locked (`SELECT … FOR UPDATE`) when issuing.
- `invoices(school_id, payment_id UNIQUE, student_id, invoice_no UNIQUE per school, issued_at, period_from_month, period_to_month, pdf_storage_key, status ENUM(ISSUED, VOID))`
  - `invoice_no` format: `{prefix}/{FY}/{000123}` e.g. `SVS/2026-27/000123`. Sequential, no gaps on success.

**Attendance**
- `holidays(school_id, date, name)`
- `student_attendance(school_id, student_id, class_id, date, status ENUM(PRESENT, ABSENT, LEAVE, HALF_DAY), marked_by, marked_at, edited_by, edited_at)` UNIQUE(student_id, date)
- `teacher_attendance(school_id, teacher_user_id, date, status ENUM(PRESENT, ABSENT, LEAVE, HALF_DAY), check_in_at, source ENUM(SELF, HEADMASTER), marked_by, edited_by, edited_at, note)` UNIQUE(teacher_user_id, date)

**Notices / assignments**
- `notices(school_id, author_user_id, type ENUM(ASSIGNMENT, NOTICE, STUDY_MATERIAL), title, body, link_url NULL, file_storage_key NULL, file_name, file_mime, file_size, audience ENUM(CLASS, STUDENTS, ALL_SCHOOL), due_date NULL, deleted_at)`
- `notice_targets(notice_id, class_id NULL, student_id NULL)`
- `notice_recipients(notice_id, student_id, read_at NULL)` — materialized at send time (read tracking).

**Payroll**
- `teacher_payments(school_id, teacher_user_id, for_month DATE, amount_paise, paid_on DATE, mode, note, recorded_by, status ENUM(ACTIVE, VOID), void_reason)`

**Notifications**
- `notifications(school_id, user_id, type, title, body, deep_link, payload JSONB, read_at)`
- `push_subscriptions(user_id, endpoint UNIQUE, p256dh, auth, user_agent, last_success_at, failed_count)`

**Audit**
- `audit_logs(school_id, actor_user_id, actor_role, action, entity_type, entity_id, before JSONB, after JSONB, ip, user_agent, created_at)` — append-only; no update/delete endpoints.

---

## 6. Permissions matrix (enforced in API services; UI only mirrors it)

| Capability | STUDENT | TEACHER | HEADMASTER |
|---|---|---|---|
| View own student profile, dues, invoices, attendance, notices | ✅ (only linked students) | — | — |
| View all students / dues / attendance | ❌ | ✅ (read-only) | ✅ |
| Create student (in-app) / approve or reject Google Form intake | ❌ | ✅ | ✅ |
| Edit student details | ❌ | ✅ own-created **while PENDING**; ✅ basic fields of ACTIVE students (name spelling, phones) — every edit audited | ✅ all |
| Change class / subjects / status (LEFT) / join & leave date | ❌ | ❌ | ✅ |
| Manage teachers (create, deactivate, reset password, assign classes) | ❌ | ❌ | ✅ |
| Fee items (class-wise & subject-wise) | ❌ | ❌ | ✅ |
| Override a month's due amount | ❌ | ❌ | ✅ (reason required) |
| Record / void payment, issue invoice | ❌ | ❌ | ✅ **only** |
| Mark student attendance | ❌ | ✅ for assigned classes, within edit window | ✅ any, any date |
| Mark own teacher attendance | — | ✅ **today only**, server time | ✅ any teacher, any date |
| Post assignment/notice/file | ❌ | ✅ to assigned classes or students in them | ✅ anyone, whole school |
| Teacher payment records | ❌ | ✅ view **own** only | ✅ create/void/view all |
| Settings, holidays, feature flags, sessions | ❌ | ❌ | ✅ |
| Audit log viewer | ❌ | ❌ | ✅ |
| Reset student PIN | ❌ | ✅ | ✅ |

Return **404** (not 403) when a user requests a resource from another school or a student not linked to them — do not leak existence.

---

## 7. Authentication

- **Students:** mobile + 6-digit PIN. PIN is generated when the student is approved, shown **once** to the approving teacher/HM (to hand over / print on the admission slip), and must be changed on first login (`must_change_secret`). Teachers/HM can reset a PIN (new one-time PIN). OTP via SMS is out of scope (paid); keep an `AuthMethod` interface so OTP can be added later.
- **Teachers / HM:** mobile + password (min 8 chars). HM sets the initial password; forced change on first login.
- Hashing: **argon2id**.
- Tokens: short-lived JWT (JSON Web Token) access token (15 min, held in memory) + rotating refresh token (30 days) in an **httpOnly, Secure, SameSite=Lax** cookie (same origin via Vercel rewrite). Refresh reuse detection → revoke the whole family.
- Lockout: 5 failed attempts per (school, phone) → locked 15 min. Also IP rate limit on `/auth/*` (e.g., `slowapi`).
- Sibling login: after login, if the phone links to >1 student, show a student picker; the selected `student_id` is sent per request and **verified** against `student_user_links` server-side.
- Deactivated user → all refresh tokens revoked immediately; next request 401.
- School resolution at login: user enters phone + secret; if the same phone exists in multiple schools, show a school picker (SaaS case). For the single-school MVP this simply resolves to one.

---

## 8. Core workflows & business rules (with edge cases)

### 8.1 Student intake — Google Form
1. `integrations/google-apps-script/Code.gs` installs an `onFormSubmit` trigger that POSTs JSON to `POST /api/v1/intake/google-form/{school_code}` with header `X-Signature: HMAC-SHA256(body, school_intake_secret)` and a timestamp header (reject if older than 5 min — replay protection).
2. Form fields: student full name, father's name, student mobile, father mobile, class, subjects (checkboxes), date of joining, address (optional), DOB (optional), **consent checkbox** (required; parent agrees to data use — DPDP Act 2023, Digital Personal Data Protection). Form response ID → `external_id`.
3. API stores the raw payload, normalizes (trim, title-case names, phone → 10-digit Indian mobile, validate `^[6-9]\d{9}$`, map class/subject names to IDs case-insensitively) and saves `intake_submissions` with status `PENDING`.
4. Duplicate detection: same `external_id` → idempotent 200, no new row. Same (normalized name + father name + class) or same student phone within the session → mark `DUPLICATE` candidate, still reviewable.
5. Unknown class/subject → status `PENDING` with `validation_errors` shown to reviewer (do not drop the submission).
6. Teacher/HM reviews in app → can edit fields → **Approve** (creates `students` ACTIVE, `student_subjects`, assigns roll no — auto-next in class unless entered manually, creates/links student login user, returns one-time PIN, `created_by`/`approved_by` = reviewer, `source = GOOGLE_FORM`) or **Reject** (reason required).
7. In-app "Add student" by teacher/HM uses the same service; `source = APP`, `created_by` = that user. Teacher-created students are tagged with the teacher's name everywhere they're listed (filterable "Added by").
8. Doc `docs/DEPLOYMENT.md` must explain step-by-step how the HM creates the Google Form and pastes `Code.gs`.

### 8.2 Fee configuration (HM page)
- HM gets a full **Fee Setup** page: per class, a table of fee items — class-wide items (apply to everyone in the class) and subject items (apply to students who take that subject). Amount per month, effective from month.
- Monthly fee for a student for month M = Σ active `CLASS` items of their class + Σ active `SUBJECT` items for subjects the student has in month M.
  - Example (class 6): Math ₹300, English ₹200, Science ₹400, no class-wide item → Math only = ₹300; Math+English = ₹500; Math+English+Science = ₹900.
- Fee change: new amount applies from its `effective_from_month`. **Already generated dues never change automatically**; HM can override them manually.
- Subject added/dropped: takes effect from the **next** month (current month's due unchanged unless HM overrides).
- Class change (HM only): from next month; same rule.

### 8.3 Monthly dues generation
- Internal job `POST /api/v1/internal/jobs/generate-dues?month=YYYY-MM` (auth: `X-Job-Token`), called by GitHub Actions on the 1st of each month 00:30 IST **and** lazily (idempotent) when an HM opens the dashboard or a student's ledger for a month that has no due yet.
- For every `ACTIVE` student (and `LEFT` students whose `leave_date` falls in that month): create `fee_dues` + `fee_due_lines` if not existing (UNIQUE(student_id, month) makes reruns safe).
- **Joining mid-month:** the joining month gets the **full** computed amount by default. HM can override (half, any amount) with a reason.
- **Leaving:** HM sets status `LEFT` + `leave_date`. Dues are generated up to and including the leaving month; the last month defaults to full, HM can override. No dues after it. The invoice shows join date / leave date and the period covered.
- Students joining in a past month (backdated): generating dues for missing past months requires an explicit HM action ("Generate dues from join month"), never silent.
- Zero-amount month (no subjects/items): create a due of ₹0 with status `PAID`, so the ledger has no gaps — or skip; **decide, document in DECISIONS.md, and test**.
- Holidays/vacation months still charge fees unless HM overrides (school policy).
- If dues are applied after a credit balance exists, auto-apply the credit (creates an allocation from the credit, audited).

### 8.4 Payment (cash) — HEADMASTER only
1. HM opens student → sees pending months (oldest first) with amounts.
2. Enters amount, date paid (default today, cannot be in the future), mode (CASH default), note. Optionally selects specific months; default allocation is **FIFO — oldest unpaid month first**.
3. Single DB transaction: insert payment → allocations → update `fee_dues.paid_amount` / status → overflow goes to `student_credit` → reserve invoice number (row lock) → insert invoice row → audit log. Commit.
4. After commit: render the PDF, upload to storage, set `pdf_storage_key`. If PDF rendering/upload fails, the payment stays valid; invoice shows "PDF pending" and a retry endpoint/job regenerates it (idempotent).
5. Notify the student user(s): in-app notification "Fees received ₹X — Invoice SVS/2026-27/000123" + web push.
6. **Idempotency:** the client sends an `Idempotency-Key` header; a repeated submit (double tap, retry after timeout) returns the original payment, never a duplicate.
7. **Void:** HM only, reason required. Reverses allocations, updates dues, marks invoice `VOID` (PDF gets a "VOID" watermark on regeneration), invoice number is **not reused**. A corrected payment gets a new invoice.
8. Overpayment allowed → credit. Negative/zero amounts rejected. Amount > 10× the total pending → require confirmation flag (typo guard).

### 8.5 Invoice
- PDF (A5 or A4, decide and document): school name/logo/address, invoice no, issue date, student name, father's name, class/section, roll no, period covered (from–to month), join/leave date when relevant, line items per month (fee item breakdown from `fee_due_lines`, overrides shown with "adjusted by HM"), amount paid, mode, remaining balance after this payment, credit balance, "Received by" (HM name).
- Hindi/Devanagari names must render correctly (test with a Hindi fixture name).
- Access: `GET /invoices/{id}/link` returns a **signed URL valid 5 minutes**; the app offers **View** (inline) and **Download**. Students can access only invoices of linked students.
- Storage key: `schools/{school_id}/invoices/{FY}/{invoice_no_sanitized}.pdf`. DB stores the key, never the PDF bytes.

### 8.6 "Pay now" UPI link (feature flag `upi_pay_link`, off by default)
- On a student's pending dues screen show **Pay via UPI**: `upi://pay?pa={vpa}&pn={school name}&am={amount}&cu=INR&tn={student roll}-{month}`; on desktop show the same as a QR code (generated client-side).
- No gateway → **not auto-verified**. The student can tap "I have paid" and enter the UPI reference → creates a `payment_claim` (PENDING). HM verifies and converts it into a normal payment (§8.4) or rejects it. (Build the claim table + flow only in the milestone that includes this flag.)

### 8.7 Student attendance
- Teacher picks class + date (default today) → list of students with one-tap status (default PRESENT, mark exceptions) → save in one request (bulk upsert).
- Teachers can mark/edit only for **assigned classes**, for today or up to `student_attendance_edit_days` back (setting, default 0 = today only). HM can edit any date. Every edit is audited (previous status kept in audit).
- No marking on holidays or weekly off days (API 422 with a clear message); HM can override.
- Students who joined after / left before the date are excluded from that day's list.
- Monthly report per student: working days, present, absent, leave, half-day (= 0.5), percentage. Generated **on demand** as PDF (`GET /attendance/students/{id}/report?month=`); students can view/download their own. On the 1st of each month, a job sends a notification "Your attendance report for <month> is ready" to every student user.

### 8.8 Teacher attendance
- Teacher taps **Mark present** once per day; the server records `date = today (IST)` and `check_in_at = now()`; the client cannot send a date. Duplicate tap → idempotent.
- Teachers cannot mark past or future dates and cannot change their record once marked; they may add a note (e.g., "leave", "half day") which the HM can act on.
- HM can create/edit any teacher's attendance for any date (source = HEADMASTER), with audit.
- Days with no record are shown as "Not marked" (not auto-ABSENT) until the HM decides; the monthly report counts them separately.
- Teacher monthly report: HM sees all; teacher sees own.
- (Not now, keep door open: location/geofence check on check-in.)

### 8.9 Assignments / notices / files
- Teacher creates a post: type, title (required), description, optional link (validated `https://`), optional file (PDF, JPG, PNG, DOCX; **≤ 10 MB**, MIME checked by magic bytes, not by extension).
- Audience: one or more **assigned** classes, or selected students within those classes. HM: any class, any students, or whole school.
- On send: materialize `notice_recipients` for students who are ACTIVE at that moment; create in-app notifications + web push. Students who join the class later do **not** see older posts (document this; it's a deliberate choice — ask the owner if unsure).
- Students see a feed (newest first) with unread badge; opening marks read. Teacher/HM see read count ("23/40 read").
- Author or HM can edit title/body or delete (soft). Editing does not re-notify unless "notify again" is ticked.
- Files are served via 5-minute signed URLs; access checked against `notice_recipients` (or author/HM).

### 8.10 Teacher payments (payroll records)
- HM records: teacher, for month, amount, paid on, mode, note. Multiple payments per month allowed (advance + balance).
- Teacher sees own history and monthly totals; never others'.
- Void with reason (HM), audited. No PDF slip in MVP (keep door open).

### 8.11 Notifications
- `notifications` table is the inbox (bell icon with unread count). Push is a best-effort copy.
- Web Push: app asks permission **only after a user action** (button "Enable notifications"), required on iOS. On iOS, show guidance "Add to Home Screen first" when not installed (detect `display-mode: standalone`).
- Remove a push subscription after HTTP 404/410 from the push service; retry transient failures max 3 times.
- Dispatch is done in-request after commit via FastAPI `BackgroundTasks` (no separate worker). For bulk sends (whole class), chunk and keep total request time reasonable; if > N recipients, enqueue in a `notification_outbox` table and have the cron job / next request drain it.

### 8.12 Dashboards & reports (HM, teachers read-only)
- HM home: this month collected vs pending, number of defaulters, today's student attendance %, teachers marked today.
- Class view: students of a class with fee status per month (paid/partial/due) — **the main screen**; filters by class, month, status, "added by".
- Defaulters list: students with dues older than N months; export CSV.
- Exports: students CSV, payments CSV (date range), attendance CSV.

---

## 9. Non-functional requirements

- **Performance:** with seed data of 500 students × 12 months × dues/payments/attendance, every list endpoint p95 < 500 ms locally; class fee view loads < 2 s on a mid-range Android over 4G. Paginate all lists (cursor or page/limit, max 100).
- **Indexes** on every foreign key and on (school_id, …) access paths; check with `EXPLAIN` in the hardening milestone.
- **Security:** OWASP basics — parameterized queries only (ORM), input validation everywhere, CORS locked to the frontend origin, security headers (CSP, HSTS, X-Content-Type-Options, frame-ancestors none), no stack traces in responses, request IDs in logs, no PII in logs (mask phones: `98xxxxxx10`).
- **Errors:** one JSON error shape: `{ "error": { "code": "FEES_ALREADY_PAID", "message": "…", "details": {…} } }`.
- **API:** versioned under `/api/v1`, OpenAPI docs enabled in non-production only.
- **Backups:** GitHub Actions weekly `pg_dump` → encrypted artifact (or private storage bucket); `docs/DEPLOYMENT.md` documents restore. Restore must be tested once on a scratch DB.
- **Privacy (DPDP):** store consent timestamp; HM can export a student's data and can anonymize a LEFT student (keeps financial records with name replaced by "Former student #id").
- **Offline/poor network (PWA):** app shell cached; read-only cached views of last-loaded dues/notices; writes require network and show clear errors. Attendance screen keeps unsaved marks in local state if the save fails, with a retry button. (No background sync in MVP.)
- **Accessibility:** labels on all inputs, sufficient contrast, works with large system font.

---

## 10. API surface (outline — generate full list in `docs/API.md`)

```
POST /auth/login            POST /auth/refresh       POST /auth/logout
POST /auth/change-secret    POST /auth/select-student
GET  /me

GET/POST/PATCH /classes, /subjects, /class-subjects, /teacher-assignments   (HM)
GET/POST/PATCH /teachers                                                     (HM)
POST /teachers/{id}/reset-password                                           (HM)

GET/POST/PATCH /students   GET /students/{id}
POST /students/{id}/reset-pin   POST /students/{id}/leave   POST /students/{id}/subjects
POST /intake/google-form/{school_code}          (HMAC)
GET  /intake?status=        POST /intake/{id}/approve   POST /intake/{id}/reject

GET/POST /fee-items   POST /fee-items/{id}/close
GET  /students/{id}/dues   PATCH /dues/{id}/override
POST /students/{id}/payments   (Idempotency-Key)    POST /payments/{id}/void
GET  /students/{id}/payments   GET /invoices/{id}   GET /invoices/{id}/link
POST /invoices/{id}/regenerate

POST /attendance/students/bulk   GET /attendance/students?class_id&date
GET  /attendance/students/{id}/report?month=
POST /attendance/teachers/check-in   PUT /attendance/teachers/{teacher_id}/{date} (HM)
GET  /attendance/teachers?month=     GET/POST /holidays

GET/POST /notices   PATCH/DELETE /notices/{id}   POST /notices/{id}/read
GET  /notices/{id}/file-link

GET/POST /teacher-payments   POST /teacher-payments/{id}/void

GET  /notifications   POST /notifications/{id}/read   POST /notifications/read-all
POST /push/subscribe   DELETE /push/subscribe

GET  /reports/dashboard   GET /reports/class-fees?class_id&month
GET  /reports/defaulters  GET /exports/{students|payments|attendance}.csv
GET  /audit-logs   (HM)

POST /internal/jobs/generate-dues       POST /internal/jobs/monthly-attendance-notify
POST /internal/jobs/drain-outbox        POST /internal/jobs/keepalive   (X-Job-Token)
GET  /health
```

---

## 11. Frontend screens

**Common:** login (phone + PIN/password), first-login change secret, sibling picker, notifications inbox, profile, enable-notifications prompt, install-app hint (Android: install prompt; iOS: "Share → Add to Home Screen" guide), "server waking up" state, offline banner.

**Student:** home (current month due, total pending, last payment, unread notices), dues & payments ledger (month list with status chips), invoices (view/download), attendance (calendar + monthly % + download report), notices feed + detail (file view/download), "Pay via UPI" (flagged).

**Teacher:** home (my classes, today's attendance pending, my check-in button), class list → students with fee status per month (read-only), add student, intake review queue, mark student attendance, post notice/assignment, my attendance, my payments.

**Headmaster:** everything a teacher has, plus: dashboard, fee setup page, payment entry + void, due override, student lifecycle (class change, subjects, leave), teacher management, teacher attendance management, teacher payments, holidays, settings & feature flags, reports/exports, audit log.

UX rules: mobile-first bottom navigation (max 5 tabs per role), large tap targets, confirmations for money actions showing the exact amount and student name, toasts for success, skeleton loaders, all amounts as ₹ with Indian digit grouping (₹1,23,456.00), dates `DD MMM YYYY`.

---

## 12. Deployment (document fully in `docs/DEPLOYMENT.md`)

- Supabase project: get the Postgres connection string (use the pooled connection for the app, direct for migrations) and S3 storage credentials; create private buckets `invoices`, `notices`.
- Render: Docker web service from `/backend`, env vars from `.env.example`, start command runs `alembic upgrade head` then `uvicorn`. Health check `/health`.
- Vercel: project from `/frontend`, `vercel.json` rewrite `/api/(.*)` → Render URL. SPA fallback to `index.html`.
- GitHub Actions: `ci.yml` (lint, type-check, unit+API tests, Playwright Chromium+WebKit against docker compose), `cron-jobs.yml` (monthly dues, monthly attendance notify, daily keepalive, weekly backup) using repository secrets.
- VAPID keys generation command documented.
- `scripts/create_school.py` + `scripts/seed_demo.py` (realistic demo: 1 school, 10 classes, 6 teachers, 500 students incl. Hindi names, siblings sharing a phone, 12 months of dues/payments/attendance).

---

## 13. Testing requirements

Create `docs/TESTING_CHECKLIST.md` mirroring the owner's tracker (IDs **AUTH-01…**, **INT-**, **FEE-**, **PAY-**, **INV-**, **ATT-**, **TAT-**, **NOT-**, **PAY-T-**, **SEC-**, **PLT-**, **PERF-**, **OPS-**). For every item note whether it is covered by an automated test (file + test name) or is manual.

Must-have automated tests (minimum):
- RBAC: every endpoint × every role → expected 2xx/403/404 (table-driven test).
- IDOR: student A cannot read student B's dues/invoices/attendance/notices/files; school X cannot read school Y's anything.
- Fee math: 1/2/3-subject combos, class-wide + subject items together, fee change mid-session, subject add/drop next month, join mid-month (full by default), leave month, HM override, zero-amount month.
- Dues job idempotency (run twice → same rows).
- Payment: FIFO allocation, partial, overpayment → credit → auto-applied next month, idempotency key, concurrent payments → no duplicate/missing invoice numbers (run 20 parallel requests), void flow, future date rejected, teacher → 403.
- Invoice PDF: renders with a Hindi name; contents match DB; signed URL expires.
- Intake: bad HMAC → 401, stale timestamp → 401, duplicate external_id → no new row, invalid phone/class → flagged not dropped, approve → student + PIN + created_by.
- Attendance: teacher outside assigned class → 403, holiday → 422, edit window, bulk upsert, report percentages (half-day = 0.5).
- Teacher attendance: self check-in today only, server time used, duplicate tap idempotent, HM edit audited.
- Notices: audience scoping, file type/size validation by magic bytes, read tracking.
- Payroll: teacher sees own only.
- Auth: lockout after 5 failures, refresh rotation + reuse detection, deactivated user blocked, forced first-login change.
- E2E (Playwright, Chromium + WebKit, mobile viewport 390×844 and 360×800): login per role, HM records payment → student sees invoice and can open it, teacher marks attendance → student sees it, teacher posts notice with PDF → student gets inbox item.

---

## 14. Milestones (stop after each one)

| # | Milestone | Done when |
|---|---|---|
| M0 | Scaffold: repo layout, docker compose (Postgres, MinIO, api, web), Makefile, CI (lint, type-check, tests), `/health`, PWA shell with manifest + icons, Vercel/Render configs, `.env.example`, docs skeleton | `make dev` runs everything; CI green; PWA installable on Android Chrome locally |
| M1 | Core: tenancy, schools/settings/flags, users, auth (PIN + password, refresh, lockout), RBAC framework, audit log, error format, `create_school.py` | Login works for all roles; RBAC + IDOR test harness in place |
| M2 | Academics + students: classes, subjects, teacher assignments, students CRUD with lifecycle, sibling linking, Google Form intake + review, Apps Script file | Form submission → pending → approve → student can log in |
| M3 | Fees: fee setup page, dues generation job (+ lazy), overrides, payments (FIFO, credit, idempotency, void), invoice numbering + PDF + signed links, student ledger UI | All fee/payment/invoice tests pass; Hindi PDF verified |
| M4 | Notifications + notices: inbox, web push (Android + iOS PWA), notices/assignments with files, read tracking | Notice with PDF reaches a student's inbox + push |
| M5 | Attendance: students (bulk mark, holidays, edit window, report PDF), teachers (self check-in, HM edit, report), monthly notify job | Attendance tests pass; reports correct |
| M6 | Payroll, dashboards, class fee view polish, defaulters, CSV exports, UPI pay link + payment claims (flagged) | HM can run a full month end-to-end |
| M7 | Hardening: 500-student seed, performance check + indexes, security headers, backup/restore drill, full E2E on Chromium + WebKit, deployment to Render + Vercel + Supabase, `TESTING_CHECKLIST.md` complete | Owner can test on his Android phone and laptop with the live URL |

---

## 15. Open questions — ask the owner before the relevant milestone (do not assume)

1. Invoice paper size: A4 or A5? (M3)
2. Zero-amount months: create a ₹0 PAID due or skip? (M3) — propose one, ask.
3. Roll numbers: auto-assigned at approval, or entered by staff? Reset every session? (M2)
4. Should students who join a class later see older notices/assignments of that class? (M4)
5. Teacher attendance: should "not marked by end of day" auto-become ABSENT after the HM's review, or stay "not marked"? (M5)
6. Is there a separate fixed monthly salary per teacher to show "pending salary", or only payment records? (M6)
7. School branding for the first school: name, logo file, address, receipt prefix, UPI VPA. (M3/M6)
