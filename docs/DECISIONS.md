# Decisions log

Every non-obvious choice made while building VidyaLedger is listed here. Brief rule §0: if the brief is
ambiguous or impossible, ask the owner, then record the answer here.
Format: **ID: decision.** Why. *(milestone, date, who decided)*

## Process

**D-001: Work happens on `dev`; `main` is what production runs.** Each milestone is committed and pushed
to `dev`, CI must be green, and the owner reviews it. After approval it is merged to `main`, which Render
and Vercel deploy from (M7). *(M0, 2026-11-29, owner)*

**D-018: Test IDs follow the owner's tracker.** The tracker uses `PAYT-01..03` for teacher payments.
Brief §13 calls them `PAY-T-`. `docs/TESTING_CHECKLIST.md` is generated from the tracker, so it uses
`PAYT-`. *(M0, 2026-11-29, Claude)*

## Local development & tooling

**D-002: RustFS 1.0.7 replaces MinIO as the local S3 stand-in.** MinIO's GitHub repo is archived, its
images were removed from Docker Hub, and quay.io now needs a login, so the brief's choice can't be
followed. RustFS is an Apache-2.0 MinIO drop-in: one container, same ports, S3 API on `:9000`, console on
`:9001/rustfs/console/`. This affects local dev and CI only. Production stays on Supabase Storage's S3 API
behind `StorageService`. A one-shot `amazon/aws-cli` container creates the `invoices` and `notices`
buckets. *(M0, 2026-11-29, owner chose RustFS over SeaweedFS and an old MinIO mirror)*

**D-003: GNU make on Windows comes from winget (`ezwinports.make`).** The brief requires `make dev/test/seed`
and the owner's machine is Windows. Recipes are plain commands with no shell-specific syntax, so they work
from cmd, PowerShell and Git Bash. *(M0, 2026-11-29, owner)*

**D-019: LF line endings enforced with `.gitattributes`.** The host is Windows and the containers are
Linux. CRLF breaks shell scripts, SQL init files and Dockerfiles inside containers. *(M0, 2026-11-29, Claude)*

**D-009: The app reads settings from environment variables only.** It never reads a `.env` file.
`docker-compose.yml` has a working default for every variable, so `make dev` works on a fresh clone with
nothing to copy. A root `.env` (gitignored) overrides compose defaults. `.env.example` documents every
variable. *(M0, 2026-11-29, Claude)*

**D-011: Tests use a separate database.** The Postgres init script creates `vidyaledger_test`, and pytest
always points `DATABASE_URL` at `TEST_DATABASE_URL`. CI uses a Postgres service container. *(M0, 2026-11-29, Claude)*

**D-012: Postgres 17 locally and in CI.** This matches the major version Supabase currently gives new
projects. Re-check when the Supabase project is created in M7. *(M0, 2026-11-29, Claude)*

**D-023: The API container doesn't wait for storage until M3.** Nothing uses S3 before M3, and leaving the
dependency out keeps `make test` and CI fast. Add `depends_on: storage-init` in M3. *(M0, 2026-11-29, Claude)*

## Backend

**D-004: Python dependencies are managed with uv 0.13.10 and `uv.lock`.** `pyproject.toml` declares lower
bounds. `uv.lock` pins every package, transitive ones included. Docker and CI install with
`uv sync --locked`. The lock is generated inside `python:3.12.16-slim-trixie` with the same uv version CI
uses, so the lockfile format always matches. *(M0, 2026-11-29, Claude)*

**D-005: SQLAlchemy is capped at 2.0.x (`<2.1`).** Brief §2 says "SQLAlchemy 2.0", but the resolver picked
2.1.9. The current lock has 2.0.58. Moving to 2.1 keeps the same typed-ORM API and is a one-line change if
the owner wants it. *(M0, 2026-11-29, Claude, following the brief literally)*

**D-006: Synchronous SQLAlchemy with psycopg 3, not asyncio.** Reasons: simpler transaction semantics for
`SELECT … FOR UPDATE` invoice counters, WeasyPrint is synchronous anyway, FastAPI runs sync endpoints in a
threadpool, and it avoids async ORM pitfalls such as implicit lazy loads. The load is one school and
hundreds of users. *(M0, 2026-11-29, Claude)*

**D-007: Server-side prepared statements are off (`prepare_threshold=None`).** Supabase's transaction
pooler requires it. The cost on direct connections is negligible at this scale. *(M0, 2026-11-29, Claude)*

**D-008: Database URLs are normalised.** `postgres://` and `postgresql://` (the forms Supabase and Render
show) are rewritten to `postgresql+psycopg://`. `DATABASE_URL_DIRECT` (non-pooled) is used for Alembic.
When it is blank, migrations fall back to `DATABASE_URL`. *(M0, 2026-11-29, Claude)*

**D-010: There are two health endpoints.** `GET /health` is liveness for Render's health check and never
touches the database, so a paused Supabase never makes Render restart a healthy process.
`GET /api/v1/health` is readiness, reachable through the Vercel rewrite. It pings the DB and returns 503
when the DB is unreachable. The frontend's "waking up server" state polls readiness. *(M0, 2026-11-29, Claude)*

**D-025: OpenAPI docs are served at `/api/docs` and `/api/openapi.json`.** Under `/api` they are reachable
through the same proxy as the API. They are disabled when `APP_ENV=production` (brief §9).
*(M0, 2026-11-29, Claude)*

**D-024: Two test locations.** Cross-cutting tests go in `backend/tests/`. Module tests go in
`backend/app/modules/<module>/tests/` (brief §3). Both are in pytest `testpaths`. *(M0, 2026-11-29, Claude)*

**D-020: Keep `httpx` for API tests (brief §2).** Starlette 1.10's TestClient now warns that httpx is
deprecated in favour of `httpx2`, Pydantic's fork. The warning is left visible rather than silenced.
Switching is a one-line dev-dependency change. That is the owner's call and is listed as a suggestion.
*(M0, 2026-11-29, Claude)*

## Frontend

**D-013: Node 24 LTS everywhere.** It is set in `.nvmrc`, the dev Docker image and CI. npm uses
`save-exact=true` with a committed `package-lock.json`, so every version is pinned. *(M0, 2026-11-29, Claude)*

**D-014: Resolved frontend versions.** React 18.3.1 (the brief says React 18), Vite 8, TypeScript 6,
Tailwind CSS 4 (CSS-first config via `@tailwindcss/vite`, no `tailwind.config.js`), ESLint 10 flat config
with typescript-eslint `strictTypeChecked`, and Zod 4. Radix UI and react-hook-form are added in M1, when
the first forms appear (brief §0.2: nothing unused). *(M0, 2026-11-29, Claude)*

**D-015: The PWA uses vite-plugin-pwa `generateSW` with `autoUpdate` for now.** M4 switches to
`injectManifest` so the service worker can handle `push` events. The service worker never serves `/api`
(`navigateFallbackDenylist`). Icons are generated from `public/logo.svg` with
`npm run generate-pwa-assets` and committed, so builds never need native image tooling.
*(M0, 2026-11-29, Claude)*

**D-016: E2E tests run against the production build.** `vite preview` on `:4173` serves the real service
worker and manifest. The projects are Chromium and WebKit at 390×844 and 360×800 (brief §13). A
Chromium-only DevTools check (`Page.getInstallabilityErrors`) proves installability on every run.
*(M0, 2026-11-29, Claude)*

**D-017: Install the PWA on an Android phone locally through USB port forwarding.** Chrome only installs
PWAs from a secure context: HTTPS or `localhost`. `http://<laptop-LAN-IP>:4173` is neither, so the phone
reaches `localhost:4173` through `chrome://inspect` port forwarding. Steps are in `DEPLOYMENT.md`.
*(M0, 2026-11-29, Claude)*

## Deployment

**D-021: The Vercel → Render rewrite has a placeholder destination.** `frontend/vercel.json` points
`/api/*` at `https://vidyaledger-api.onrender.com`. Vercel rewrites can't read env vars, so the URL is
replaced with the real Render service URL in M7. *(M0, 2026-11-29, Claude)*

**D-022: Render region is Singapore.** It is the closest Render region to India. *(M0, 2026-11-29, Claude)*

## Owner answers to brief §15 (asked 2026-11-29, before M1)

**D-026: Invoice paper size is A5.** It is half of A4, so two invoices print on one sheet. *(owner)*
**D-027: A month with ₹0 due gets a ₹0 `PAID` row.** The ledger never has gaps. *(owner)*
**D-028: Roll numbers are auto-assigned and editable, per session.** At approval the next free number in
the class is filled in, staff can change it, and numbering restarts each academic session. *(owner)*
**D-029: Late joiners don't see older notices.** Recipients are fixed when a post is sent, as the brief
says. *(owner)*
**D-030: A day with no teacher attendance stays "Not marked".** It is not auto-ABSENT, and the HM decides
what it should be. *(owner)*
**D-031: Payroll keeps payment records only.** There is no fixed salary and no "pending salary" in the MVP.
*(owner)*
**D-032: The first school uses placeholder branding.** It shows as "Demo Public School" with prefix DPS.
The HM edits it in Settings, or the values are passed to `create_school.py`. *(owner)*

## M1: core, auth, RBAC, audit

**D-033: Tenant scoping is automatic at the session level.** A `do_orm_execute` hook adds
`with_loader_criteria(TenantScoped, school_id == tenant)` to every ORM SELECT, UPDATE and DELETE that
touches a tenant table. Tenant tables are detected anywhere in the statement, subqueries included, via
`find_tables`. If no scope is set the hook raises `TenantScopeError`. A `before_flush` hook fills in or
checks `school_id` on writes. Cross-school code opts out explicitly with `system_scope()`. Regression
test: a pagination count once leaked other schools' totals (`test_counts_and_subqueries_are_scoped_too`).
Raw SQL on tenant tables must add its own `school_id` filter. *(M1, Claude)*

**D-034: Enums are VARCHAR + CHECK, not native PG enums.** Adding a value later is a constraint change,
not an `ALTER TYPE`. *(M1, Claude)*

**D-035: `created_by`/`updated_by` are plain UUID columns without FKs.** They record who acted, and the
audit log is the authoritative trail. FK constraints there would only add write overhead and deletion
ordering problems. *(M1, Claude)*

**D-036: The `/auth/*` rate limit is an in-memory sliding window,** 30/min per IP and path, in place of
slowapi. One Render process makes in-memory storage enough, and it avoids compatibility risk with
Starlette 1.x. Per-(school, phone) lockout is the main defence. docker compose raises the limit to
600/min so parallel E2E logins don't trip it. *(M1, Claude)*

**D-037: Refresh tokens rotate and carry a family id.** Presenting an already-rotated token revokes the
whole family (theft), except within 10 s of the rotation when a replacement exists. That case returns
`REFRESH_RACE` (two tabs refreshing together) and the client retries once. *(M1, Claude)*

**D-038: Login asks "Student / Parent" or "Teacher / Headmaster" first** (`kind`). This picks the PIN
keypad or the password field and narrows which accounts are checked. If the same phone and secret
match in several schools, the response asks the user to choose a school. *(M1, Claude)*

**D-039: Locked accounts get HTTP 423 `ACCOUNT_LOCKED`.** A wrong *current* secret on change-secret gets
422 `CURRENT_SECRET_WRONG`. 401 is reserved for "your session is invalid", which the client answers by
refreshing or logging out. *(M1, Claude)*

**D-040: The refresh cookie is `vl_refresh`:** httpOnly, SameSite=Lax, `Path=/api/v1/auth`, and Secure
in production (`COOKIE_SECURE` can override). The access token lives in JS memory only. The selected
child for sibling logins lives in `sessionStorage`. *(M1, Claude)*

**D-041: Tests build the schema with Alembic once per run and TRUNCATE every table after each test.**
This tests the migrations too. The suite refuses to run unless the database name ends in `_test`, so it
can never wipe dev data. *(M1, Claude)*

**D-042: RBAC coverage is read from the OpenAPI schema.** FastAPI 0.165 no longer flattens included
routers into `app.routes`, so `test_every_route_is_in_the_rbac_matrix` reads `app.openapi()["paths"]`.
*(M1, Claude)*

**D-043: Audit log append-only is enforced by a DB trigger** that rejects UPDATE/DELETE on `audit_logs`.
TRUNCATE in tests is unaffected. *(M1, Claude)*

**D-044: Frontend lint relaxes three strict rules for idiomatic React:** `no-confusing-void-expression`
is off, `no-misused-promises` has `attributes: false`, and `prefer-nullish-coalescing` ignores strings.
*(M1, Claude)*

**D-045: E2E uses `scripts/seed_e2e.py`.** It is idempotent, refuses to run in production, and creates
school E2E with known accounts. Playwright's `globalSetup` runs it via
`docker compose exec -T api …`. *(M1, Claude)*

**D-046: The secrets scan runs gitleaks v8.30.1 from its Docker image** over the full git history in
CI. Its two allowlist entries (the temp-password alphabet, and env var *names* in `render.yaml`) are in
`.gitleaks.toml`. *(M1, Claude)*

**D-047: Unhandled exceptions are caught in the request-context middleware.** Starlette's outermost 500
handler runs after the request context is gone, so catching earlier means the 500 body still carries
the request id. Stack traces are never returned. *(M1, Claude)*

## M2: academics, students, Google Form intake

**D-048: Child tables carry `school_id` too.** This covers class_subjects, teacher_class_assignments,
student_subjects, student_user_links and intake_submissions. The brief's schema lists them without it,
but adding it brings them under the automatic tenant guard (D-033) instead of relying on joins.
*(M2, Claude)*

**D-049: The family login phone is `father_phone`.** Siblings share it: one STUDENT login per phone,
linked to each child. `student_phone` is stored for contact and duplicate detection only. Changing
`father_phone` moves the child to the login for the new number, creating it with a one-time PIN if
needed. *(M2, Claude)*

**D-050: The intake signature covers `"{timestamp}.{body}"`, not just the body.** This binds the
timestamp to the signature, so a captured request can't be replayed with a fresh timestamp. Requests
older than 5 minutes get 401 `TIMESTAMP_STALE`. A re-delivered `external_id` returns 200 with the
original row. An unknown school code returns 404, a disabled flag returns 403, and bodies over 64 KB
return 422. *(M2, Claude)*

**D-051: In-app "Add student" creates an ACTIVE student straight away.** It gets a roll number, a login
and a one-time PIN. The matrix lets teachers create students and approve intake, so a second approval
step would add nothing. An optional **Save as draft** creates a `PENDING` student (no login, no roll
number). Its creator or the HM can edit every field and activate it later. This is what the brief's
"teacher edits own-created while PENDING" rule applies to. *(M2, Claude)*

**D-052: Approving an intake submission is one call** that carries the reviewer's corrected fields.
There is no separate PATCH. Possible duplicates get status `DUPLICATE` but can still be approved.
Unticked consent is stored with a validation error. Approval then needs consent from the form, or the
reviewer's explicit confirmation (recorded with a timestamp). *(M2, Claude)*

**D-053: A class change applies to the student record immediately.** Already-generated dues never
change (M3). Subjects not offered in the new class are dropped from next month, and the roll number is
re-assigned in the new class unless one is given. *(M2, Claude)*

**D-054: Subject add/drop takes effect from next month** (or from the join month if the student hasn't
started yet). Dropped subjects close with `to_month` = current month, so the current month is still
charged. Added subjects open with `from_month` = next month. *(M2, Claude)*

**D-055: Endpoint shapes.** Class subjects are set with `PUT /classes/{id}/subjects` (replace the
whole set), not a separate `/class-subjects` resource. A teacher's classes come from
`GET /classes?mine=true`. Teachers only see their own teacher assignments. *(M2, Claude)*

**D-056: Form class labels are matched loosely.** "Class VI-A", "6a", "6 A", "6-A" and Roman numerals
I–XII all work, and so do subject names or codes in any letter case. Anything unmatched is flagged for
the reviewer and never dropped. *(M2, Claude)*

**D-057: Access-token expiry is checked against `app.core.clock`,** not PyJWT's wall clock, so tests
can freeze time across the whole app. *(M2, Claude)*

**D-058: Leaving closes the student's subjects at the leave month.** The family login stays active, so
they can still see history and siblings. *(M2, Claude)*

## M3: fees, payments, invoices

**D-059: Storage tests run against a real S3 (RustFS).** Locally that is docker compose. In CI the
backend job starts the `storage` service, and buckets are `test-invoices` and `test-notices`. This
lets the 5-minute signed-URL expiry be tested for real (INV-05). *(M3, Claude)*

**D-060: Presigned URLs use `S3_PUBLIC_ENDPOINT_URL`.** The API reaches storage at `storage:9000`
inside compose, but the browser needs `localhost:9000`. In production both are the Supabase
endpoint. *(M3, Claude)*

**D-061: Credit = Σ active payments − Σ their allocations.** Every allocation belongs to a payment
and is tagged `DIRECT` (made when the payment was recorded) or `CREDIT` (the payment's leftover used
on a later due). `student_credit` is a cache. Voiding a payment drops all of its allocations from
the totals, so the dues it covered reopen, and any other credit is then re-applied. *(M3, Claude)*

**D-062: An override below the amount already paid is refused** (422 `OVERRIDE_BELOW_PAID`). Void
the payment first. Setting a month to ₹0 marks it `WAIVED`. *(M3, Claude)*

**D-063: With no months selected, a payment pays the oldest dues first (FIFO).** When the HM ticks
specific months, any leftover stays as credit and is used automatically when the next dues appear.
*(M3, Claude)*

**D-064: The `Idempotency-Key` header is required** (8–80 characters). It is stored on the payment,
unique per school. A replay returns the original payment with 200. Reusing a key for another
student is 409. *(M3, Claude)*

**D-065: Invoice numbers are `{prefix}/{FY}/{000001}`.** The FY (April–March) comes from the IST
issue date. Numbers are allocated under a row lock on `invoice_counters`, so they are sequential
with no gaps on success. 20 parallel payments are tested (PAY-08). Voided numbers are never reused.
The balance, credit and "received by" name are snapshotted at issue, so a regenerated PDF prints the
same figures. *(M3, Claude)*

**D-066: The invoice PDF is rendered in a background task after the response.** The first WeasyPrint
render on a cold instance can take several seconds. The request's DB session is closed before the
render takes its own. "View invoice" retries for about 12 s while the PDF is `PDF_PENDING`. The
daily keepalive job retries PDFs that failed, and `POST /invoices/{id}/regenerate` re-renders on
demand. *(M3, Claude)*

**D-067: The invoice lists the months this payment paid (its `DIRECT` allocations)** with their fee
lines and any HM adjustment. A leftover is printed as "kept as advance". The paper is A5 (D-026),
fonts are bundled Noto Sans + Noto Sans Devanagari, and Pango/HarfBuzz are installed in the Docker
image and the CI runner. *(M3, Claude)*

**D-068: One daily cron at 00:30 IST** runs keepalive plus "generate dues for the current month".
That call is idempotent, so it creates rows only on the first run of a month and later runs heal a
missed day. This replaces a monthly-only cron. Jobs are skipped until the repository variable
`API_BASE_URL` is set. GitHub disables scheduled workflows in public repos after 60 days without
commits. *(M3, Claude)*

**D-069: Lazy generation.** Opening a student's ledger, or recording a payment, generates that
student's current-month due if it is missing (idempotent). Past months are never generated silently
(FEE-10). *(M3, Claude)*

**D-070: Billing rules.** `PENDING` drafts are never billed. `LEFT` students are billed up to and
including their leaving month. Class history isn't stored: a due uses the student's class when it is
generated, and generated dues never change. *(M3, Claude)*

**D-071: The school logo** is PNG/JPEG ≤ 1 MB, checked by magic bytes. It is stored privately in the
invoices bucket and embedded in the PDF as a data URI. *(M3, Claude)*

## M4: notifications, Web Push, notices

**D-072: The in-app inbox is the source of truth; push is a copy.** Every event inserts one
`notifications` row per family or staff login, plus one `notification_outbox` row. The outbox is
drained by a `BackgroundTasks` job right after the request, and by the daily cron
(`/internal/jobs/drain-outbox`) for stragglers. Big class sends therefore never slow the request.
Delivery goes through a `Channel` interface, so SMS or WhatsApp could be added later without
touching callers. *(M4, Claude)*

**D-073: One notification per login per event.** Siblings on one family login get one alert. Notice
read tracking is per student, and opening a notice marks it read for the selected child. *(M4,
Claude)*

**D-074: Push is on only when VAPID keys are configured** (`scripts/vapid_keys.py`). Without them
everything works except the phone alert. Logging out unsubscribes the browser, so a shared phone
stops getting the previous user's alerts. *(M4, Claude)*

**D-075: Push failures.** A 404/410 from the push service deletes the subscription (NOT-07). Other
failures are retried, up to 3 attempts per outbox row, then the row is marked `FAILED`. The inbox
item always stays. *(M4, Claude)*

**D-076: The service worker moved to `injectManifest`** (`src/sw.ts`, type-checked with its own
`tsconfig.sw.json`, WebWorker lib). It precaches the shell, never touches `/api`, shows push
notifications, and focuses or opens the deep link when one is tapped. *(M4, Claude)*

**D-077: Who sees a notice.** Students see notices where one of their linked children is a
recipient. Teachers see their own posts. The HM sees all. Anything else returns 404. Teachers may
target only their assigned classes or students in them. Only the HM may post to the whole school.
*(M4, Claude)*

**D-078: Notice files** may be up to min(10 MB, the school's `max_upload_mb`) and must be PDF, JPG,
PNG or DOCX, detected by magic bytes. A DOCX must be a zip containing `word/document.xml`, so an
.exe renamed to .pdf or a random zip is refused. Files are stored privately and served through
5-minute signed links. *(M4, Claude)*

**D-079: Editing a notice** can change its title, body, link and due date. "Notify again" is
optional. Deleting is a soft delete. *(M4, Claude)*

**D-080: The unread badge polls** every 60 s and on app focus. There are no websockets on the free
tier. *(M4, Claude)*

**D-081: The E2E `expect` timeout is 10 s.** Four browser projects share one local API and PDF
renderer, so the first response can be slow. *(M4, Claude)*

**D-082: One attendance row per student per day**, keyed (student, date) with the class
captured at marking time. Re-saving updates the row; it never inserts a second one. Saves for the
same class are serialised with a row lock on the class, so two teachers saving together cannot
race. *(M5, Claude)*

**D-083: The register defaults to PRESENT.** Teachers mark only the exceptions (Absent, Leave, Half
day) and save once. If saving fails, the marks stay on screen with a Retry button. Nothing is
queued offline: the brief has no offline writes. *(M5, Claude)*

**D-084: Working days** are the days of the month that are not a holiday or weekly off, from the
student's join date to the earlier of their leave date and today. An off day still counts when
attendance was actually marked on it (HM override). Percentage = (present + 0.5 × half day) /
working days, rounded to one decimal. Leave counts as not present. *(M5, Claude)*

**D-085: Teacher edit windows.** Teachers can change student attendance from today back
`student_attendance_edit_days` days (default 0 = same day only). Teachers can add a note to their
own day within `teacher_attendance_edit_days`. The HM can change any past date. Future dates are
refused for everyone. *(M5, Claude)*

**D-086: Teacher check-in uses server time only.** The day and timestamp come from the API clock
(IST), so a wrong phone clock cannot backdate attendance. Days with no row show as "Not marked"
and are never filled in automatically (owner answer, §15). *(M5, Claude)*

**D-087: "Report ready" runs once per school per month.** The daily cron calls the job every day;
a `job_runs` row (unique on school, job, period) makes every call after the first a no-op. Each
family login gets one notification, with a deep link to `/attendance?month=YYYY-MM`. *(M5, Claude)*

**D-088: The E2E school has no weekly off,** so attendance specs pass on any day of the week.
Playwright runs 2 workers (the same as CI) with a 60 s test timeout. Login waits up to 20 s. With
four workers on one single-process API, argon2 logins and PDF renders took up to 11 s, and the
tests flaked. *(M5, Claude)*

**D-089: Payroll is records only** (owner answer, §15 Q6). There is no salary master and no
"pending salary". The teacher page shows payments and per-month totals of active rows. Teachers
asking for anyone else's records get 404, never 403. *(M6, Claude)*

**D-090: Dashboard figures.** "Collected" is what has been allocated to this month's dues, and
"pending" is what is still open on them, so the progress bar is about this month's bill. "Received"
(cash taken this month for any month) and "outstanding" (all open dues) are shown underneath. The
dashboard and the class view generate the current month's dues lazily (brief §8.3). Past months are
never generated implicitly. *(M6, Claude)*

**D-091: Defaulter = oldest unpaid month at least N months old** (default N = 1: anything unpaid
from before this month). LEFT students stay on the list while they owe money. The HM can choose
1/2/3/6 months. *(M6, Claude)*

**D-092: The class fee view uses the current class roll.** A student appears in a month's view
if they had joined by the end of the month and had not left before it began. A student with no due
that month shows as "Not billed" (NONE). The summary always covers the whole class; the status and
"added by" filters only narrow the list. *(M6, Claude)*

**D-093: CSV exports are HM-only.** They hold phone numbers, addresses and dates of birth.
Teachers can read the defaulters list on screen. Files are UTF-8 with a BOM, rupees are plain
numbers, and text that starts with `= + - @` gets a leading `'` so spreadsheet apps cannot run it
as a formula. *(M6, Claude)*

**D-094: UPI claims are never auto-verified** (no gateway, brief §8.6). A UTR can sit on only one
live claim, enforced by a partial unique index on (school, reference) where status ≠ REJECTED, and
it is refused if an active payment already carries it. Approval locks the claim and records a
normal UPI payment with the Idempotency-Key `claim:<id>` in the same commit. A second approval
waits, then gets 409. *(M6, Claude)*

**D-095: The QR code is generated in the browser** with `qrcode-generator` 2.0.4 (MIT, no
dependencies) as a data-URL image, with no HTML injection. It is shown only on non-touch screens.
Phones get the `upi://` button, which opens the UPI app chooser. *(M6, Claude)*

**D-096: actionlint runs in CI.** `cron-jobs.yml` had a plain YAML scalar containing `: `. GitHub
could not parse the file, so the scheduled jobs never ran, and each push only showed a 0-second
"failure". *(M6, Claude)*

**D-097: Offline = read-only copies of what was last loaded** (brief §9). Successful queries for
dues, payments, claims, notices, the inbox, attendance reports, the teacher month, teacher payments
and holidays are persisted to `localStorage` with TanStack Query persist (max age 7 days, version
buster). The signed-in user (`/me`) is also kept. If the phone has no network at start-up, the app
opens in an "offline" state with that data and the existing offline banner, and resumes the real
session when the network returns. Both copies are deleted on logout or when the session is lost.
Responses are not cached in the service worker: the Cache API is keyed by URL only, so a second
person on a shared phone could be shown the first person's data. *(M7, Claude)*

**D-098: Security headers in two places.** The API sends a deny-all CSP (it only returns JSON, PDF and
CSV), `nosniff`, `DENY`, `no-referrer`, `no-store`, and HSTS in production. The SPA's CSP
(`script-src 'self'`, `style-src 'self' 'unsafe-inline'` for React/Radix style attributes,
`img-src 'self' data: blob:` for the QR code, `connect-src 'self'` since `/api` is same-origin,
`frame-ancestors 'none'`) lives in `vercel.json`. `vite preview` serves the same headers, so the E2E
suite runs under the production CSP. *(M7, Claude)*

**D-099: Search text is literal.** `%`, `_` and `\` in search boxes are escaped
(`app/core/search.py`), so "%" doesn't match everyone. Values always go through bound parameters
(ORM). Bad enum or uuid filters return 422 with the standard error shape, never a database error
(SEC-01). *(M7, Claude)*

**D-100: Anonymization keeps money, removes identity** (brief §9 DPDP). It applies to LEFT students
only and asks for an explicit `confirm: true`. Financial and attendance rows stay, under
`Former student #<id>`. Phones are replaced with stable `0xxxxxxxxx` placeholders, which are never
valid mobiles, so unique keys still hold and nobody can sign in with them. The append-only audit log
keeps its historical before/after values: it is the school's legal record and only the HM can read
it. That is why the anonymize audit row itself records no names. *(M7, Claude)*

**D-101: Every foreign key and every tenant table has a leading index,** enforced by
`tests/test_indexes.py`. It found `payment_claims.payment_id`, which is now indexed. Query plans on
the 500-student demo data are in TESTING_CHECKLIST PERF-02. *(M7, Claude)*

**D-102: Backups are encrypted workflow artifacts** (90 days), not a storage bucket. They are free,
need no extra credentials, and are encrypted with AES-256 (`gpg --symmetric`) because anyone with
read access to the repo can download artifacts. Restore uses `pg_restore` from the same Postgres 17
image. *(M7, Claude)*

**D-103: Demo data** (`make seed`): 1 school, 10 classes, 6 teachers, 500 students (about 15 %
Devanagari names, about 8 % siblings sharing a login), a fee rise in April, some mid-year joiners
and leavers, 12 months of dues and payments through the real payment service (FIFO, invoices,
credit), bulk-inserted attendance, holidays and teacher payments. Payment habits are prompt, late,
partial or defaulter. Fixed random seed; refused in production. Every demo login shares one PIN and
one password, printed at the end. *(M7, Claude)*

**D-104: Free-tier production notes.** Render's free instance sleeps after 15 minutes (the first
request takes about 1 minute; the app shows "waking up" and retries) and has no Shell, so
`create_school.py` runs from a laptop against the direct DB URL. `JWT_SECRET`/`JOB_TOKEN` are
Render-generated. Supabase's free project pauses after a week without activity, which the daily
keepalive prevents. *(M7, Claude)*

**D-105: The Supabase project is in Singapore, next to Render** (Render has no India region). The
API makes many short database round trips per request, so the API and the DB must share a region.
Mumbai → Singapore adds about 60 ms per query, which is up to a second per page. The phone → Singapore
hop happens once per request. Use the session pooler (5432) for migrations and backups, because the
free direct connection is IPv6-only. The Supabase Data API is switched off. *(Deploy, Claude)*

**D-106: The phone wakes Render by calling it directly.** While the free instance sleeps, a request
that arrives through Vercel's `/api` rewrite gets an instant `502` with `x-render-routing: no-deploy`
and does not wake it; a request straight to `*.onrender.com` does (about 40 s). So on start-up,
on reopening after 10 minutes, and after any failed API call, the app also sends one `no-cors`,
cookie-less `GET` to Render's `/api/v1/health` (`lib/serverWake.ts`, at most one in flight, at most
every 15 s). It keeps polling the same-origin `/api/v1/health` to know when it is ready, and all
real API calls stay same-origin (D-021). The URL is taken from the `vercel.json` rewrite on Vercel
builds only (`VERCEL=1`), so local runs and E2E never call production. E2E points it at the local
API instead. CSP `connect-src` now also allows the Render origin (amends D-098). *(Deploy, Claude)*
