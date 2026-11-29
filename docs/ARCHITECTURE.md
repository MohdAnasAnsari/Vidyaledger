# Architecture

> Status: M0 (scaffold). Sections marked *(planned)* describe the target from the brief and are filled in
> as milestones land. The full spec is in [BRIEF.md](BRIEF.md). Choices are recorded in [DECISIONS.md](DECISIONS.md).

## Big picture

```
Phone / laptop browser (PWA)
        │  https://<app>.vercel.app      ← one origin: no CORS, first-party cookies
        ▼
Vercel (static React build)
        │  /api/*  ── rewrite ──►  Render free web service (Docker)
        │                              FastAPI modular monolith
        │                                  │            │
        │                                  ▼            ▼
        │                        Supabase Postgres   Supabase Storage (S3 API)
        │                        (plain Postgres)    private buckets: invoices, notices
        ▼
GitHub Actions cron ──► authenticated /api/v1/internal/jobs/* (dues, notify, keepalive, backup)  (planned)
```

- **One origin.** The browser only talks to Vercel. Vercel rewrites `/api/*` to Render, so refresh-token
  cookies are first-party (`SameSite=Lax`) and no CORS preflight is needed. Locally, the Vite dev and
  preview servers proxy `/api` the same way.
- **Authorization lives in the API.** Supabase is used as plain Postgres and S3 storage only, with no
  Supabase Auth or RLS, so the app can move to any Postgres or S3 host (brief §2).
- **Free-tier realities.** Render sleeps after about 15 minutes idle. The frontend shows a "waking up
  server" state while it polls `GET /api/v1/health` with backoff for about 75 seconds (D-010). A daily
  keepalive job keeps Supabase from pausing *(planned, M3/M7)*.

## Backend (`/backend`)

```
app/
  main.py            create_app(): middleware, routers under /api/v1
  core/              config (env-only settings), db (engine, session, Base), health
                     (planned: security, errors, audit, tenancy, pagination)
  modules/<name>/    models.py · schemas.py · service.py · router.py · permissions.py · tests/
  models_registry.py imports every module's models so Alembic autogenerate sees them
migrations/          Alembic (direct DB URL), naming convention for stable constraint names
tests/               cross-cutting tests (pytest + httpx TestClient, real Postgres)
scripts/             create_school.py (M1), seed_demo.py (M7)
```

Rules (brief §3, §4):
- **Routers are thin.** Business rules live in `service.py`. Modules call each other's *service
  functions*, never each other's models from a router.
- **Tenancy** *(planned, M1)*: every tenant table has `school_id`. Every query is scoped by the
  authenticated user's school, never by a value from the request. A shared helper plus a test makes a
  forgotten filter fail loudly.
- **Money** is integer paise (`BIGINT`). **Time** is stored as `timestamptz` in UTC, and business dates use
  `Asia/Kolkata`. Nothing financial is hard-deleted. Every create, update, delete or void writes an
  audit row *(planned, M1)*.
- **Database access** is synchronous SQLAlchemy 2.0 with psycopg 3 and one session per request (D-006).
  Prepared statements are off for Supabase's pooler (D-007).

## Frontend (`/frontend`)

```
src/
  app/        App (providers), router, AppShell (header + safe areas), pages
  features/   one folder per module: pages, components, API hooks  (M0: health/ServerStatus)
  lib/        api client (same-origin fetch), i18n (en + hi), TanStack Query client
  locales/    en.json, hi.json
public/       logo.svg + generated PWA icons
e2e/          Playwright smoke tests (Chromium + WebKit, 390×844 and 360×800)
```

- **PWA** via `vite-plugin-pwa` (D-015): manifest, precached app shell, `autoUpdate` service worker. The
  service worker never touches `/api`.
- **Mobile-first**: works at 360 px, touch targets ≥ 44 px (`min-h-11`), `env(safe-area-inset-*)` for
  iPhone standalone mode.
- **i18n**: i18next with English and Hindi from day one. The chosen language is remembered per device
  (best-effort `localStorage`), and `<html lang>` follows it.
- **Capacitor-friendly** *(later)*: no browser-only APIs that would block a native wrap.

## Local topology (`docker compose`)

| Service | Image | Port(s) | Purpose |
|---|---|---|---|
| `db` | postgres:17.12-alpine | 5432 | dev DB `vidyaledger` + test DB `vidyaledger_test` |
| `storage` | rustfs/rustfs:1.0.7 | 9000 (S3), 9001 (console) | S3 stand-in for Supabase Storage (D-002) |
| `storage-init` | amazon/aws-cli:2.42.5 | — | one-shot: creates `invoices`, `notices` buckets |
| `api` | `backend/Dockerfile` (dev) | 8000 | FastAPI with `--reload`, runs `alembic upgrade head` on start |
| `web` | `frontend/Dockerfile` (dev) | 5173 | Vite dev server, proxies `/api` → `api:8000` |

## CI (`.github/workflows/ci.yml`)

`backend` (ruff, ruff format, mypy strict, alembic upgrade, pytest on Postgres 17) and `frontend` (eslint
with no warnings allowed, prettier, `tsc -b`, build) run in parallel. Then `e2e` starts `db` and `api`
with docker compose and runs Playwright on Chromium and WebKit against the production build.
