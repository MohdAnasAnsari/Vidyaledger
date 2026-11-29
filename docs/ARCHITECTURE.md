# Architecture

> Status: M7 (all milestones built). The full spec is in [BRIEF.md](BRIEF.md). Choices are recorded in
> [DECISIONS.md](DECISIONS.md), endpoints in [API.md](API.md).

## Big picture

```
Phone / laptop browser (PWA)
        │  https://<app>.vercel.app      ← one origin: no CORS, first-party cookies
        ▼
Vercel (static React build + security headers)
        │  /api/*  ── rewrite ──►  Render free web service (Docker)
        │                              FastAPI modular monolith
        │                                  │            │
        │                                  ▼            ▼
        │                        Supabase Postgres   Supabase Storage (S3 API)
        │                        (plain Postgres)    private buckets: invoices, notices
        ▼
GitHub Actions ──► cron-jobs.yml: X-Job-Token calls to /api/v1/internal/jobs/*
                   (keepalive, attendance "report ready", push outbox, monthly dues) daily 00:30 IST
               └─► backup.yml: weekly pg_dump → gpg → artifact (Monday 02:00 IST)
```

- **One origin.** The browser only talks to Vercel. Vercel rewrites `/api/*` to Render, so refresh-token
  cookies are first-party (`SameSite=Lax`). Locally, the Vite dev and preview servers proxy `/api` the
  same way.
- **Authorization lives in the API.** Supabase is used as plain Postgres and S3 storage only, with no
  Supabase Auth or RLS, so the app can move to any Postgres or S3 host (brief §2).
- **Free-tier realities.** Render sleeps after about 15 minutes idle. The frontend shows a "waking up"
  state and retries with backoff (D-010). The daily keepalive job keeps Supabase from pausing.
  PDFs render in a background task after the response (D-066).

## Backend (`/backend`)

```
app/
  main.py            create_app(): middleware (security headers, request id/logging, CORS),
                     error handlers, every router under /api/v1
  core/              config (env only) · db · tenancy (automatic school_id scoping) · security
                     (argon2id, JWT) · errors (one JSON shape) · audit (append-only) · pagination ·
                     ratelimit · storage (S3) · files (magic-byte checks) · money · clock (IST) ·
                     search (literal LIKE) · security_headers · logging (phone masking)
  modules/
    schools users academics students fees payments invoices   (M1–M3)
    notifications notices                                     (M4)
    attendance jobs                                           (M5, jobs since M3)
    payroll reports upi                                       (M6)
    privacy                                                   (M7: DPDP export / anonymize)
  templates/pdf/     invoice.html, attendance_report.html (WeasyPrint, Noto Sans + Devanagari)
  models_registry.py imports every module's models so Alembic autogenerate sees them
migrations/          Alembic (direct DB URL), naming convention for stable constraint names
tests/               pytest against real Postgres: RBAC matrix over every route, IDOR, fee maths,
                     payments, invoices, intake, attendance, notices, payroll, reports, UPI,
                     security, privacy, index coverage
scripts/             create_school.py · seed_e2e.py · seed_demo.py · perf_check.py · vapid_keys.py
```

Each module has `models.py`, `service.py` and `router.py` (plus `schemas.py` where they're shared).

Rules (brief §3, §4):
- **Routers are thin.** Business rules live in `service.py`. Modules call each other's service functions.
- **Tenancy**: every tenant table has `school_id`. A `do_orm_execute` hook adds
  `school_id = <current school>` to every SELECT, including subqueries. A `before_flush` guard refuses
  writes to another school, and `system_scope()` is the explicit opt-out for jobs and scripts.
  Resources from another school or an unlinked child return 404.
- **Money** is integer paise (`BIGINT`). **Time** is stored as `timestamptz` in UTC, and business dates use
  `Asia/Kolkata`. Nothing financial is hard-deleted (void with a reason). Every change writes an
  audit row in the same transaction, and a DB trigger makes `audit_logs` append-only.
- **Database access** is synchronous SQLAlchemy 2.0 with psycopg 3 and one session per request (D-006).
  Prepared statements are off for Supabase's pooler (D-007). Every foreign key and tenant table has a
  leading index (`tests/test_indexes.py`).
- **Concurrency**: gap-free invoice numbers come from row-locked counters. Payments carry an
  `Idempotency-Key`. Attendance saves lock the class row, and a payment claim is locked while it is
  approved.

## Frontend (`/frontend`)

```
src/
  app/        App (providers), router, AppShell (header, bell, bottom nav, offline banner), guards
  features/   academics attendance audit auth fees health intake notices notifications payroll
              reports settings students teachers upi
  components/ ui primitives (44 px targets), Dialog/ConfirmDialog (Radix), toasts, icons
  lib/        api client (same-origin fetch, silent refresh), i18n (en + hi), format (₹, IST dates),
              queryClient, offlineCache, download, push
  locales/    en.json, hi.json (complete)
  sw.ts       service worker: precache + SPA fallback, Web Push display and click
e2e/          Playwright: Chromium + WebKit at 390×844 and 360×800, laptop 1366×768 for layout
```

- **PWA** via `vite-plugin-pwa` in `injectManifest` mode (D-015): manifest, precached app shell, and a
  custom service worker for Web Push. The service worker never caches `/api`.
- **Offline (read-only)**: TanStack Query persist keeps the last-loaded dues, payments, notices,
  inbox and attendance in `localStorage` for 7 days, and the app can start offline from it. Writes
  need the network. Everything is wiped on logout (D-097).
- **Mobile-first**: works at 360 px, touch targets ≥ 44 px, safe-area insets for iPhone standalone mode.
- **Security headers**: CSP and friends in `vercel.json`. `vite preview` serves the same headers, so
  E2E runs under them (D-098).
- **i18n**: i18next, English and Hindi. The language is remembered per device, and `<html lang>`
  follows it.

## Local topology (`docker compose`)

| Service | Image | Port(s) | Purpose |
|---|---|---|---|
| `db` | postgres:17.12-alpine | 5432 | dev DB `vidyaledger` + test DB `vidyaledger_test` |
| `storage` | rustfs/rustfs:1.0.7 | 9000 (S3), 9001 (console) | S3 stand-in for Supabase Storage (D-002) |
| `storage-init` | amazon/aws-cli:2.42.5 | — | one-shot: creates `invoices`, `notices` buckets |
| `api` | `backend/Dockerfile` (dev) | 8000 | FastAPI with `--reload`, runs `alembic upgrade head` on start |
| `web` | `frontend/Dockerfile` (dev) | 5173 | Vite dev server, proxies `/api` → `api:8000` |

## CI and automation (`.github/workflows/`)

- `ci.yml`, on every push and PR:
  - repo checks: gitleaks over the full history, and actionlint on the workflows;
  - backend: ruff, ruff format, mypy strict, alembic upgrade, pytest on Postgres 17;
  - frontend: eslint (no warnings allowed), prettier, `tsc -b`, build;
  - e2e: docker compose and Playwright against the production build.
- `cron-jobs.yml`: daily jobs through the API (skipped until `API_BASE_URL` is set).
- `backup.yml`: weekly encrypted `pg_dump` (skipped until the backup secrets are set).
