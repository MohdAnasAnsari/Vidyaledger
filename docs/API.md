# API reference

> Status: M0. Only the health endpoints exist. Each milestone adds its endpoints here. The planned surface
> is in [BRIEF.md §10](BRIEF.md). Interactive docs run at `http://localhost:8000/api/docs` (disabled in
> production).

## Conventions

| Topic | Rule | Since |
|---|---|---|
| Base path | Everything under `/api/v1`, except `GET /health` (Render liveness) | M0 |
| Origin | Browsers call `/api/*` on the frontend origin (Vercel rewrite, Vite proxy locally) | M0 |
| Errors | `{ "error": { "code": "…", "message": "…", "details": {…} } }` | M1 (planned) |
| Auth | `Authorization: Bearer <access JWT>` + httpOnly refresh cookie | M1 (planned) |
| Tenancy | `school_id` always comes from the authenticated user, never from the request | M1 (planned) |
| Cross-tenant / unlinked access | 404, not 403, so existence isn't leaked | M1 (planned) |
| Money | Integer paise in JSON (`amount_paise`) | M3 (planned) |
| Pagination | `limit` ≤ 100, cursor or page | as lists appear |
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
