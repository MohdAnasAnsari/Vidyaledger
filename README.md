# VidyaLedger

Mobile-first school fees, attendance and notices app (PWA). It covers subject-wise and class-wise monthly
fees, cash payments with PDF invoices, student and teacher attendance, notices and assignments, and
teacher payment records, with role-based access for students, teachers and the headmaster. It is built
for one school today on a multi-tenant SaaS foundation.

**Stack:** React 18 + Vite + TypeScript PWA · FastAPI + SQLAlchemy 2.0 + Alembic · PostgreSQL ·
S3-compatible storage. Hosting: Vercel (frontend) and Render (API), with Supabase providing Postgres and
Storage. Everything runs on free tiers.

## Status

| Milestone | Scope | State |
|---|---|---|
| M0 | Scaffold: compose, Makefile, CI, `/health`, PWA shell, deploy configs, docs | ✅ |
| M1 | Tenancy, schools, users, auth (PIN/password), RBAC, audit log | ✅ |
| M2 | Academics, students, Google Form intake | ✅ |
| M3 | Fees, dues job, payments, invoices (PDF) | ✅ |
| M4 | Notifications, web push, notices/files | ✅ |
| M5 | Student and teacher attendance | ✅ |
| M6 | Payroll, dashboards, exports, UPI link | ✅ |
| M7 | Hardening, performance, backups, deployment | ✅ (production deploy needs the owner's accounts: [DEPLOYMENT.md §3](docs/DEPLOYMENT.md)) |

## Quick start

You need Docker Desktop and GNU make (Windows: `winget install ezwinports.make`). For end-to-end tests you
also need Node 24.

```bash
make dev     # db + storage + api + web, with hot reload
```

Open http://localhost:5173 (app) and http://localhost:8000/api/docs (API). `make help` lists every
target: `test`, `lint`, `fmt`, `migrate`, `e2e`, `pwa-preview`, and more.

Want something to click through? `make seed` creates a demo school with 500 students and 12 months of
fees, payments and attendance. Sign in as the Headmaster with `9100000001` / `Demo-School-2026`.
Teachers are `9100000011` to `9100000016` with the same password, and families use any father phone
with PIN `135790`.

## Docs

| | |
|---|---|
| [docs/BRIEF.md](docs/BRIEF.md) | The build brief (the spec) |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the pieces fit |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Every decision and open question |
| [docs/API.md](docs/API.md) | Endpoints and conventions |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Local setup, PWA install, production (Supabase + Render + Vercel), backups/restore |
| [docs/TESTING_CHECKLIST.md](docs/TESTING_CHECKLIST.md) | The 83-case test tracker with coverage |
| [docs/ONBOARD_NEW_SCHOOL.md](docs/ONBOARD_NEW_SCHOOL.md) | Adding a school |

## Branches

- `main`: what production runs
- `dev`: active development. Each milestone lands here, is reviewed, then merges to `main`

## License

[GNU AGPL-3.0](LICENSE)
