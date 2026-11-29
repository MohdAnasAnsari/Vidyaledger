# Deployment & local setup

> Status: M0. Local development and local PWA install testing are complete. The production sections
> describe the config that exists today (`render.yaml`, `frontend/vercel.json`) and are completed and
> verified end-to-end in M7.

## 1. Local development

**Prerequisites:** Docker Desktop (running), GNU make (Windows: `winget install ezwinports.make`, then open
a new terminal), and Node 24 for `make e2e` and `make pwa-preview`.

```bash
make dev        # builds and starts db, storage, storage-init, api, web (Ctrl+C to stop)
# or
make up         # same, in the background; returns once everything is healthy
```

| URL | What |
|---|---|
| http://localhost:5173 | Web app (Vite dev server, hot reload) |
| http://localhost:8000/api/docs | API docs (Swagger UI) |
| http://localhost:8000/health | API liveness |
| http://localhost:9001/rustfs/console/ | Storage console. Login: `vidyaledger` / `vidyaledger-secret` |
| localhost:5432 | Postgres. User/password/db: `vidyaledger`. Tests use `vidyaledger_test` |

Other targets: `make test`, `make lint`, `make fmt`, `make migrate`, `make revision m="add x"`,
`make logs`, `make down`, `make clean` (also deletes local data volumes), `make e2e`. Run `make help`
for the list.

No `.env` is needed: compose has defaults for every variable. To override one, create `.env` next to
`docker-compose.yml`. See [.env.example](../.env.example).

## 2. Install the PWA on an Android phone (PLT-01)

Chrome only offers **Install app** on HTTPS or `localhost`. Opening `http://<laptop-IP>:4173` from the
phone will load the page but won't offer install. USB port forwarding makes the phone's `localhost` reach
the laptop:

1. Start the API: `make up`.
2. Serve the production build (service worker on): `make pwa-preview` → http://localhost:4173.
3. On the phone, turn on **Developer options → USB debugging** and connect it to the laptop by USB.
4. On the laptop, open Chrome at `chrome://inspect/#devices`, click **Port forwarding…**, add
   `4173` → `localhost:4173`, tick **Enable port forwarding** and press **Done**. Accept the USB-debugging
   prompt on the phone.
5. On the phone's Chrome, open `http://localhost:4173`. You should see the green "Server connected"
   card.
6. Chrome menu (⋮) → **Install app** (or **Add to Home screen → Install**).
7. Expected (PLT-01): the VidyaLedger icon is on the home screen, and it opens full-screen with no
   browser UI.

The `e2e` suite runs the same installability check automatically in Chromium (`smoke.spec.ts › Chromium
reports the app as installable`).

## 3. Production *(completed in M7)*

### Supabase (Postgres + Storage)
- Create a project in the closest region (Mumbai if offered).
- **Database → Connect**: copy the *transaction pooler* URL (port 6543) → `DATABASE_URL`, and the
  *direct* URL (port 5432) → `DATABASE_URL_DIRECT` (used only for migrations). `postgresql://` URLs are
  accepted as-is (D-008).
- **Storage**: create private buckets `invoices` and `notices`. Under **Storage → S3 connection**, enable
  S3 and create an access key → `S3_ENDPOINT_URL`, `S3_REGION`, `S3_ACCESS_KEY_ID`,
  `S3_SECRET_ACCESS_KEY`.

### Render (API)
- **New → Blueprint** → this repo. `render.yaml` defines a free Docker web service (`backend/Dockerfile`,
  `prod` stage) in Singapore, deploying from `main`, with health check `/health`.
- Render asks for the `sync: false` variables: `CORS_ORIGINS` (the Vercel URL), the two DB URLs, and the
  S3 values.
- On every start the container runs `alembic upgrade head`, then `uvicorn` on `$PORT`.

### Vercel (frontend)
- **New Project** → this repo, **Root Directory** `frontend` (framework Vite, output `dist`).
- Edit `frontend/vercel.json` and replace `https://vidyaledger-api.onrender.com` with the real Render URL
  (D-021). `/api/*` is rewritten to Render and everything else falls back to `index.html`.
- `sw.js` and the manifest are served with `no-cache`, so app updates reach phones promptly.

### GitHub Actions
- `ci.yml` runs on every push to `main`/`dev` and on every PR.
- `cron-jobs.yml` (monthly dues, attendance notify, keepalive, weekly backup) arrives with the jobs in
  M3/M5/M7, together with the `X-Job-Token` secret, VAPID key generation (M4) and backup/restore steps (M7).

## 4. Google Form admissions (Headmaster)

Parents fill a Google Form. Each answer lands in the app's **Admission queue**, where a teacher or the
headmaster checks it and approves it (this creates the student and a one-time PIN) or rejects it.

### 4.1 Create the form

In Google Forms, create a form with these questions. Titles must match `CONFIG.QUESTIONS` in
`Code.gs`, or you can edit `Code.gs` to match your titles.

| Question title | Type | Notes |
|---|---|---|
| Student's full name | Short answer | Required |
| Father's name | Short answer | Required |
| Student's mobile number (optional) | Short answer | |
| Father's mobile number | Short answer | Required. This number becomes the family's login |
| Class | Dropdown | Options exactly like the app's classes, e.g. `6-A`, `7`. `Class VI-A` and `6a` are also understood |
| Subjects | Checkboxes | Subject names or codes as set up in the app |
| Date of joining | Date | Required |
| Address (optional) | Paragraph | |
| Date of birth (optional) | Date | |
| Consent | Checkboxes, one option, required | e.g. "I agree that the school may store and use this information to run fee, attendance and notice services (DPDP Act 2023)." |

Unknown classes or subjects and invalid numbers are **not dropped**. The submission waits in the
queue with the problem highlighted, and the reviewer fixes it.

### 4.2 Connect the form to the app

1. In the app: **More → Settings → Google Form admissions**. Copy the **Webhook URL** and the
   **Secret**.
2. In the form editor: **⋮ → Apps Script**. Delete the sample code and paste
   [`integrations/google-apps-script/Code.gs`](../integrations/google-apps-script/Code.gs).
3. Fill `WEBHOOK_URL` and `SECRET` at the top. Click 💾 Save.
4. Choose `installTrigger` in the function list and press **▶ Run**. Approve the permission prompts.
   They let the script read form responses and call the app.
5. Submit a test response. It appears under **More → Admission queue** within a few seconds (up to a
   minute if the server was asleep).

If the secret ever leaks, press **Rotate secret** in Settings and paste the new one into `Code.gs`.
Old signatures stop working immediately.

## 5. Web Push (phone notifications)

1. Generate keys once: `docker compose run --rm api python scripts/vapid_keys.py`.
2. Set `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` and `VAPID_SUBJECT` (e.g. `mailto:you@example.com`) on
   the API (Render). Locally, put them in `.env` next to `docker-compose.yml` and run `make up`.
3. In the app: **Notifications → Enable notifications**. Android Chrome works from the browser or the
   installed app. iPhone (iOS 16.4+) needs **Share → Add to Home Screen** first, and must then be
   opened from the home-screen icon.
4. Changing the keys later invalidates every existing subscription: users must enable notifications
   again.

Without keys, everything works except the phone alert. The bell inbox is always the source of truth.
