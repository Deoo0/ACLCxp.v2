# Getting Started with ACLCxp

Everything needed to run, check, and deploy the system — consolidated from the root `README.md`, the deployment guides, and the QA recipes. Command paths are verified against the repository.

**Prerequisites:** Python **3.13** (pinned in `backend/.python-version`), **Node.js 22.12+**, PostgreSQL. PowerShell examples below assume the repository root unless a step says otherwise.

---

## 1. Repository layout

```text
backend/apps/             Django applications and tests
backend/config/settings/  development, production, test settings
backend/render_build.py   deployment build script (deps + collectstatic + migrate)
frontend/src/             React pages, components, routes, API services
frontend/vercel.json      SPA routing (single rewrite to index.html)
docs/                     feature and operational guides
```

---

## 2. Backend setup

```powershell
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env`:

```dotenv
DEBUG=True
SECRET_KEY=<your-generated-private-secret>
DATABASE_URL=postgresql://<user>:<password>@localhost:5432/<database>
ALLOWED_HOSTS=localhost,127.0.0.1
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

> ⚠️ `backend/.env.example` ships with an **insecure example `SECRET_KEY` and database password** — replace both. Generate a real secret with:
> ```powershell
> .\venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"
> ```

Initialize and run:

```powershell
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py seed_houses      # idempotent
.\venv\Scripts\python.exe manage.py createsuperuser
.\venv\Scripts\python.exe manage.py runserver
```

- API: `http://localhost:8000/api/` · Django admin: `http://localhost:8000/admin/`
- Dev settings are the default. They **override** the env `CORS_ALLOWED_ORIGINS` with the list in `backend/config/settings/development.py` — edit that file for another frontend port or a LAN address.
- To serve mobile devices on your network use `.\venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000` (dev settings already allow all hosts).

---

## 3. Frontend setup

```powershell
cd frontend
npm ci
```

Create `frontend/.env.local` **by hand** (there is no `.env.example`):

```dotenv
VITE_API_URL=http://localhost:8000
```

```powershell
npm run dev      # → http://localhost:5173
```

- `VITE_API_URL` is the backend origin **without** `/api` — the client appends `/api` itself.
- Restart Vite after changing any env var.
- Available scripts: `npm run dev`, `npm run build` (runs `tsc -b` type-check), `npm run lint`, `npm run preview`. **There is no frontend unit-test runner** — validation is lint + build (see §5).

---

## 4. First administrator workflow

1. Sign in with the superuser account.
2. **Admin → Seasons** → create a season → open **Registration**.
3. Populate the eligible student roster (**Users → Student roster**, CSV import up to 5,000 rows).
4. Generate and distribute season activation tickets.
5. Move the season to **Active** — this unlocks student dashboards.

Students need an *eligible roster entry* **and** a *redeemed current-season ticket*. Draft/Closed seasons lock student access (fails closed); staff and admins can still sign in. Full rules: [FEATURE_GUIDE.md](FEATURE_GUIDE.md) §1–3.

---

## 5. Validation (run before pushing)

From `backend`:

```powershell
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py test --settings=config.settings.test
```

- Test settings = in-memory SQLite (`config/settings/test.py`).
- PostgreSQL variant (row-lock/concurrency tests): set `TEST_DATABASE_URL` to a dedicated PostgreSQL server, then
  `.\venv\Scripts\python.exe manage.py test --settings=config.settings.test_postgres` — Django creates/drops a separate test DB; the user needs create-database permission.

From `frontend`:

```powershell
npm run lint
npm run build
```

There is no Makefile and no pytest — plain Django test runner plus ESLint/`tsc`.

---

## 6. Optional live QA harnesses

Standalone Node scripts in `frontend/scripts/` (run as `node frontend/scripts/<name>`; they use installed Microsoft Edge and honor `PLAYWRIGHT_MODULE` for a local Playwright). They are **not** wired into `package.json`.

| Script | What it checks |
| --- | --- |
| `mobile-live-check.cjs` | Student + admin pages at 320–1440 px against a real API |
| `season-live-check.cjs` | Season gate behavior (Draft/Registration/Active/Closed) |
| `ticket-qr-live-check.cjs` | Ticket number + QR token scanning end-to-end |
| `student-pass-ui-check.cjs` | Downloadable QR pass UI |
| `admin-attendance-ui-check.cjs` | Three-view attendance workspace |
| `query-policy-check.mjs`, `image-variants-check.mjs`, `scanner-loading-check.cjs` | Performance behaviors |

**Mobile-live recipe** (real API, no mocks):

1. `backend`: `venv\Scripts\python.exe scripts\mobile_qa_server.py` — creates a unique temp PostgreSQL DB, migrates, seeds, serves at `http://127.0.0.1:8001`.
2. Frontend: `VITE_API_URL=http://127.0.0.1:8001` and `npm run dev -- --host 127.0.0.1 --port 5174 --strictPort`.
3. Project root: set `QA_MANIFEST` to the temp JSON path the server printed, then `node frontend/scripts/mobile-live-check.cjs`.
4. Stop: create an empty `<manifest>.stop` file (drops the temp DB; auto-stops after 20 min), then stop Vite.

> The manifest contains generated credentials — **never commit or share it**. Your application database is not modified.

**Mobile over LAN:** same Wi-Fi; add your laptop IP to `CORS_ALLOWED_ORIGINS` in `backend/config/settings/development.py` (an older doc cited a wrong path for this file), then `npm run dev -- --host`.

---

## 7. Deployment (free-tier pilot: Vercel + Render + Neon)

Full detail: [free-testing-deployment.md](free-testing-deployment.md). Use a **new Neon testing project** — never point a test deployment at real school data.

| Component | Target |
| --- | --- |
| React frontend | Vercel (root `frontend`, Vite, `npm ci` → `npm run build` → `dist`) |
| Django API | Render Web Service (root `backend`, build `python render_build.py`) |
| PostgreSQL | Neon (pooled string → `DATABASE_URL`, direct string → `MIGRATION_DATABASE_URL`) |
| Uploaded media | Database-backed storage via Django |

**Render start command:**

```text
gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 1 --threads 2 --timeout 120 --access-logfile - --error-logfile -
```

**Render env vars:**

```dotenv
DJANGO_SETTINGS_MODULE=config.settings.production
DEBUG=False
SECRET_KEY=<new-random-private-secret>
DATABASE_URL=<Neon-pooled-string>
MIGRATION_DATABASE_URL=<Neon-direct-string>
ALLOWED_HOSTS=<your-service>.onrender.com
TRUST_PROXY_SSL_HEADER=True
SECURE_SSL_REDIRECT=True
DB_DISABLE_SERVER_SIDE_CURSORS=True
DB_CONN_MAX_AGE=60
GROQ_API_KEY=<optional: powers admin "ask your data">
```

**Vercel env vars:** `VITE_API_URL=https://<render-host>` (**no `/api` suffix**) and `VITE_API_TIMEOUT_MS=90000` (covers Render's cold start). Vercel must **rebuild** after env changes. Never put DB credentials or Django secrets in Vercel vars.

**After the Vercel URL exists**, add to Render and redeploy:

```dotenv
CORS_ALLOWED_ORIGINS=https://<vercel-app>
CSRF_TRUSTED_ORIGINS=https://<vercel-app>,https://<render-host>
```

Exact origins, no trailing slashes, comma-separated. Don't allow all preview domains.

**Admin creation without a Render shell** (Render Free has no SSH) — run locally against only the Neon test DB, in a fresh PowerShell:

```powershell
$env:DATABASE_URL = Read-Host 'DIRECT Neon TEST connection string'
$env:SECRET_KEY = Read-Host 'Render SECRET_KEY'
$env:ALLOWED_HOSTS = 'localhost,127.0.0.1'
$env:CORS_ALLOWED_ORIGINS = ''
cd backend
.\venv\Scripts\python.exe manage.py createsuperuser --settings=config.settings.production
```

Close the terminal afterwards. There is no bootstrap-password route in the app.

**Gotchas:**
- Migrations run **during the Render build** on the free tier — a failed migration fails the build, and DB changes are not rolled back if a later deployment fails.
- Health check: `https://<service>.onrender.com/api/users/health/` (root `/` may 404).
- Camera scanning requires HTTPS or localhost.
- Free tier is a **pilot only** — cold starts after inactivity, not certified for 100–500 concurrent users. Test with synthetic records and staged load before any real event.

---

## 8. Environment variables (complete list)

**Backend** (read in `backend/config/settings/*.py` and `backend/apps/ai/views.py`):

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Required; Django secret |
| `DEBUG` | Debug mode (never `True` in production) |
| `DATABASE_URL` | Primary PostgreSQL connection |
| `MIGRATION_DATABASE_URL` | Optional direct (unpooled) URL for migrations |
| `TEST_DATABASE_URL` | Test-PostgreSQL server (`test_postgres` settings only) |
| `ALLOWED_HOSTS` | Comma-separated hostnames |
| `CORS_ALLOWED_ORIGINS` | Allowed frontend origins (dev settings override) |
| `CSRF_TRUSTED_ORIGINS` | Trusted origins for CSRF |
| `MEDIA_ROOT` | Optional local media root (dev) |
| `DB_DISABLE_SERVER_SIDE_CURSORS`, `DB_CONN_MAX_AGE` | Pooling/keep-alive tuning (Render) |
| `SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS`, `TRUST_PROXY_SSL_HEADER` | HTTPS enforcement behind proxy |
| `GROQ_API_KEY` | Optional — enables admin AI analytics (server-side only) |
| `GROQ_AI_MODEL` | Optional, default `openai/gpt-oss-120b` |
| `RENDER_EXTERNAL_HOSTNAME` | Auto-set by Render |

**Frontend** (bundled by Vite — only `VITE_*` works):

| Variable | Purpose |
| --- | --- |
| `VITE_API_URL` | Backend origin, **no** `/api` suffix |
| `VITE_API_TIMEOUT_MS` | Optional request timeout, default 20,000 ms |

---

## 9. Troubleshooting

| Symptom | Fix |
| --- | --- |
| Frontend can't reach API | Check `VITE_API_URL` has no trailing `/api`; restart Vite after env changes |
| CORS errors in dev | Edit `backend/config/settings/development.py` (dev settings override `.env`) |
| Mobile device can't connect | Same Wi-Fi + laptop IP in the CORS list + `npm run dev -- --host` + `runserver 0.0.0.0:8000` |
| Students can't log in | Expected if no current season or it's Draft/Closed — access fails closed by design |
| AI analytics returns 503 | `GROQ_API_KEY` not set on the backend |
| Backend slow on first request | Render free-tier cold start — `VITE_API_TIMEOUT_MS=90000` covers it |
| Images 404 in production | Run `migrate` then `preserve_uploads`; media is DB-backed in production |
| Password forgotten | No self-service reset — the student UI directs to the SSC Office |
