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

## Open questions (brief §15): ask before the milestone

| # | Question | Needed by | Status |
|---|---|---|---|
| 1 | Invoice paper size: A4 or A5? | M3 | open |
| 2 | Zero-amount months: create a ₹0 PAID due, or skip? | M3 | open (a proposal will come with M3) |
| 3 | Roll numbers: auto-assigned at approval or entered by staff? Reset every session? | M2 | open |
| 4 | Should students who join a class later see older notices of that class? | M4 | open |
| 5 | Teacher attendance: does "not marked" become ABSENT after HM review, or stay "not marked"? | M5 | open |
| 6 | Fixed monthly salary per teacher (to show "pending salary"), or payment records only? | M6 | open |
| 7 | First school's branding: name, logo, address, receipt prefix, UPI VPA | M3/M6 | open |
