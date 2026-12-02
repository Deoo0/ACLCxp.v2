# ACLCxp API Reference

Endpoints, permissions, models, and configuration as they exist in the code. Base URL in development: `http://localhost:8000/api/`. All paths below are relative to `/api/`. Lists return `{status, count, next, previous, data}` (page_size 20, `page_size` param, max 100).

Source of truth: `backend/config/urls.py` and each app's `urls.py`. When this file and an older doc disagree, follow the code.

---

## 1. Authentication

JWT via `simplejwt` — custom endpoints only (no `token/obtain_pair`).

| Setting | Value |
| --- | --- |
| Access token | 1 hour |
| Refresh token | 7 days, rotated + blacklisted after use |
| Revocation | `CHECK_REVOKE_TOKEN=True` — refresh re-verifies the revocation claim |
| User model | `users.User` (`USERNAME_FIELD = student_id`, email unique) |
| Default permission | `IsAuthenticated` for everything unless overridden |

Frontend behavior: attach `Authorization: Bearer <access>`; on 401 refresh once via `token/refresh/` and retry (shared pending promise).

### Auth endpoints — `/api/auth/`

| Method | Path | Permission | Notes |
| --- | --- | --- | --- |
| POST | `login/` | AllowAny | `{student_id, password}` → `{access, refresh, user}` |
| POST | `logout/` | IsAuthenticated | Blacklists the refresh token |
| POST | `token/refresh/` | AllowAny | Rotates tokens; **re-checks the season gate** |
| GET | `me/` | IsAuthenticated | Current profile; season-gated for students |
| POST | `registration/verify-ticket/` | AllowAny | Ticket number or QR → signed receipt (15 min TTL) |
| POST | `registration/verify-student/` | AllowAny | Roster check → signed activation token (600 s), or staff activation-code path (24 h) |
| POST | `registration/activate/` | AllowAny | Creates the user + redeems ticket atomically. Throttled **8/hour** |

> Legacy `POST /api/users/register/` always returns **410 Gone** — use the ticket-verified flow.

### Roles

`STUDENT`, `STAFF`, `ORGANIZER`, `ADMIN` (+ `is_superuser`). Helpers in `apps/core/permissions.py`:

- `is_admin` — superuser or role `ADMIN`
- `IsSchoolAdmin` — admin gate used across the console
- `IsEventCreator` — ADMIN/ORGANIZER; `can_manage_event` also checks the organizer owns that event
- `CanApproveAttendance` (`apps/analytics/daily_attendance.py`) — ADMIN/STAFF/ORGANIZER

> Django `is_staff` ≠ app role `STAFF`. `is_staff` alone grants nothing in the API.

---

## 2. Season gate (read this before integrating)

`SeasonMiddleware` (`apps/seasons/middleware.py`) enforces lifecycle on every request:

- Students may only hit `/api/auth/{login, token/refresh, me, logout}/` and `/api/seasons/{access, redeem}/` without `workspace_access` → otherwise **403 `SEASON_ACCESS_REQUIRED`**.
- Login/refresh return **403 `SEASON_NOT_OPEN`** for students when the season isn't open (fails closed).
- `/api/auth/registration/*` blocked unless season is `REGISTRATION|ACTIVE` → **409**.
- Writes to `/api/events/`, `/api/admin/{matchups,results,attendance,points,tickets}/`, `/api/attendance/daily/` blocked when season is `CLOSED` → **409**; results/attendance/points blocked unless `ACTIVE`.
- Non-GET `/admin/` writes blocked when the season is closed.
- All non-GET `/api/` + `/admin/` writes take `select_for_update` row locks (PostgreSQL required).

`SeasonManager` (`apps/seasons/scope.py`) auto-scopes `.objects` to the current season; models expose `.all_objects` for export/purge/archives.

---

## 3. Endpoint map

### Users — `/api/users/`

| Method | Path | Permission |
| --- | --- | --- |
| GET | `health/` | AllowAny — deployment health check |
| GET/POST | `echo/` | IsSchoolAdmin |
| GET | `list/` | IsSchoolAdmin, paginated |
| POST | `register/` | AllowAny → always **410** |
| PATCH | `<user_id>/` | IsAuthenticated — self or admin (self edits limited to `phone_number, contact_person, contact_number, bio, profile_photo`) |

### Houses — `/api/houses/`

| Method | Path | Permission |
| --- | --- | --- |
| GET | `` | AllowAny — active houses |
| POST | `add/` | IsSchoolAdmin |

### Events — `/api/events/` (DefaultRouter)

| Method | Path | Permission |
| --- | --- | --- |
| GET/POST | `` | Auth; visibility filtered by `visible_events()`/`eligible()` |
| GET/PUT/PATCH/DELETE | `<pk>/` | Auth; manage = admin or owning organizer |
| GET/POST/PUT/PATCH/DELETE | `categories/` | list/retrieve AllowAny, writes IsSchoolAdmin |
| GET | `filter-options/` | IsSchoolAdmin |
| POST | `<pk>/archive/` | IsSchoolAdmin — completed/cancelled only |
| POST | `archive-year/` | IsSchoolAdmin |
| POST | `<pk>/register/` | Student — empty JSON body; 201 new, 200 unchanged, 409 full |
| POST | `<pk>/cancel-registration/` | Student — optional `{reason}` |
| GET | `<pk>/registrations/` | Organizer/admin |
| GET | `my-registrations/` | Student |

List query params: `search`, `status`, `category`, `attendance_mode`, `upcoming=true`, `mine=true`, `archive=active|archived|all`, `year`, plus `page_size`.

Lifecycle: `DRAFT → PUBLISHED|CANCELLED → ONGOING|CANCELLED → COMPLETED`. Capacity/counter changes lock the event row in `transaction.atomic`.

### Seasons — `/api/seasons/`

| Method | Path | Permission |
| --- | --- | --- |
| GET/POST | `` | IsSchoolAdmin |
| GET/PATCH/DELETE | `<pk>/` | IsSchoolAdmin |
| POST | `<pk>/transition/` | IsSchoolAdmin — Draft → Registration → Active → Closed |
| POST | `<pk>/academic-year/` | IsSchoolAdmin — link championship year (permanent) |
| GET | `<pk>/summary/` | IsSchoolAdmin |
| POST | `<pk>/export/` | IsSchoolAdmin — ZIP download, `X-Season-Export-Digest` header |
| POST | `<pk>/purge/` | IsSchoolAdmin — typed name + digest confirmation |
| GET | `access/` | IsAuthenticated → `{season, enrolled, can_access, can_redeem}` |
| POST | `redeem/` | STUDENT only — throttled `account_activation` |

### Competitions feed — `/api/competitions/`

| Method | Path | Permission |
| --- | --- | --- |
| GET | `` | AllowAny, paginated — `tab=matches|match-results` |

### Analytics / admin console — `/api/admin/…` (all `IsSchoolAdmin`)

| Prefix | Endpoints |
| --- | --- |
| `admin/dashboard/` | GET summary |
| `admin/field-limits/` | GET (IsAuthenticated) — `TEXT_LIMITS` for editors |
| `admin/users/` | GET list/detail, PATCH, DELETE, `filter-options/` |
| `admin/roster/` | CRUD, `POST <pk>/activation-code/`, `POST bulk/` (1–5000 rows) |
| `admin/tickets/` | `list`, `export/` (CSV), `template/` (xlsx), `import/`, `generate/`, `toggle/<pk>/`, `batch-delete/`, `DELETE <pk>/` |
| `admin/houses/` | GET/POST/PATCH/DELETE |
| `admin/attendance/` | `list`, `check_in/`, `<pk>/correct/`, `export/` (streaming CSV) |
| `admin/points/` | `list`, `award/` (**requires `idempotency_key`**), `<pk>/reverse/` |
| `admin/results/` | `list`, `create/`, `<pk>/correct/` |
| `admin/matchups/` | CRUD + `POST <pk>/winner/` |
| `admin/audit/` | `list` |
| `admin/settings/` | `list`, `PATCH <pk>/` |

### Attendance — `/api/attendance/` (mounted via `apps/analytics/urls.py`)

| Method | Path | Permission |
| --- | --- | --- |
| POST | `preview/` | CanApproveAttendance — `{token}` or `{student_id}` → signed `identity_proof` (**5 min TTL**) |
| GET/POST | `daily/` | CanApproveAttendance — Asia/Manila school day, future dates rejected |

Submit attendance with the `identity_proof` from preview; missing/mismatched/expired → rejected.

### Student portal — `/api/portal/` (all GET, IsAuthenticated)

`summary/`, `merit/`, `attendance/`, `attendance-overview/`, `event-pass/` (STUDENT only — SVG QR, `Cache-Control: no-store`).

### AI — `/api/ai/`

| Method | Path | Permission |
| --- | --- | --- |
| POST | `ask/` | IsSchoolAdmin, throttle `ai_ask` **60/hour** |

Body: `{"message": "..."}` (max 400 chars). Returns `{answerable, question, query, total, rows, scope}` or `{answerable:false, message}`; **503** if `GROQ_API_KEY` is missing. Model emits only an allowlisted QuerySpec — Django computes all numbers. One `AuditLog` (`action=AI_ASK`) per question.

### Media — `/media/…`

`media/houses/<32-hex>.{jpg,png}` and `media/events/<32-hex>.{jpg,png}` with `?width=320|640|1280` (never upscale, EXIF-aware, immutable cache + variant ETags, per-worker LRU: 32 variants × ≤512 KB × 1 h).

---

## 4. Models (key ones)

| Model | App | Key fields / rules |
| --- | --- | --- |
| `User` | users | `student_id` (unique, username), email unique, `role`, FK `house`, `is_active` |
| `StudentRoster` | users | `student_number` unique, program/year/section, `is_eligible`, OneToOne → User |
| `IntramuralsTicket` | users | `ticket_number` (6 or 11 digits) unique, `qr_token` unique, `status AVAILABLE\|REDEEMED\|DISABLED`, FK `redeemed_by` → roster, FK `season` |
| `QRCode` | users | OneToOne user, base64 `code_data`, HMAC `signature` |
| `House` | houses | name/color/logo/motto + denormalized `total_points`, `current_rank`, `member_count` (**summaries — rebuild from ledger**) |
| `HouseStanding` | houses | period snapshot; unique `(season, house, period_type, period_start)` |
| `EventCategory` | events | name/slug/icon/color/display_order |
| `Event` | events | title/slug (unique per season), FK category/organizer, `attendance_mode PER_EVENT\|DAILY\|NONE`, capacity/`current_registered`, visibility `PUBLIC\|PROGRAM\|HOUSE\|PRIVATE` + `allowed_programs/houses/year_levels` JSON, points fields, `status DRAFT\|PUBLISHED\|ONGOING\|COMPLETED\|CANCELLED`, `archived_at`, check constraints |
| `EventTeam` | events | event+house unique, `members` JSON |
| `EventRegistration` | events | event+user unique; `status REGISTERED\|WAITLISTED\|ATTENDED\|CANCELLED\|NO_SHOW`, `waitlist_position` |
| `Attendance` | attendance | event+user unique, `scan_method QR_CODE\|MANUAL\|BULK_IMPORT`, `is_valid` |
| `ScanLog` | attendance | every attempt incl. failures |
| `Season` | seasons | `academic_year` (`YYYY-YYYY`), `status DRAFT\|REGISTRATION\|ACTIVE\|CLOSED`, `is_current` (partial unique `one_current_season`), `exported_at/export_digest`, `purged_at` |
| `SeasonMembership` | seasons | unique `(season, user)`, OneToOne ticket — validity requires same-season redeemed ticket + roster eligibility |
| `MatchAnnouncement` | results | bracket match: houses/teams + `source_one/two` self-FKs (cycle-checked), `winner_side`, `is_published` |
| `EventResult` | results | event (+user unique when INDIVIDUAL), `rank`, `points_awarded`, `is_verified` |
| `PointsTransaction` | results | `transaction_type PARTICIPATION\|PERFORMANCE\|MANUAL_ADJUSTMENT\|PENALTY\|BONUS`, **unique `source_key`** (`attendance:<id>`, `result:<id>`, `manual:<uuid>`), signed `points`, `is_approved`/`is_reversed`, partial indexes for effective points |
| `AuditLog` | analytics | actor, action, resource_type, changes JSON, status |
| `SystemSetting` | analytics | editable keys: `leaderboard_house_visibility`, `announcement`, `support_email`, `merit_milestone`, `registration_enabled` |
| `UploadedImage` | core | `name` + `content` BinaryField — production media storage |

Models with only tables (no views): `Attendance`/`ScanLog` (no urls), `Notification`/`EmailLog`, and `apps/ai` (migration-only, kept installed to drop the retired chatbot tables).

---

## 5. Configuration

Settings modules: `config.settings` → `development` by default; `production` for deploys; `test` / `test_postgres` for tests. Read via **python-decouple**.

| Variable | Where | Controls |
| --- | --- | --- |
| `SECRET_KEY` | base | required |
| `DEBUG` | base (default False) | debug mode |
| `DATABASE_URL` | base/development | primary PostgreSQL (`dj_database_url`, `conn_max_age=600`) |
| `MIGRATION_DATABASE_URL` | render_build.py | unpooled URL used for `migrate` during build |
| `TEST_DATABASE_URL` | test_postgres | opt-in PG tests (must be postgresql) |
| `ALLOWED_HOSTS` | base/production | hosts (production appends `RENDER_EXTERNAL_HOSTNAME`) |
| `CORS_ALLOWED_ORIGINS` | base/production | CORS (dev hardcodes Vite `:5173` incl. `192.168.0.100:5173`) |
| `CSRF_TRUSTED_ORIGINS` | production | CSRF |
| `MEDIA_ROOT` | base | default `backend/media` (dev filesystem) |
| `DB_DISABLE_SERVER_SIDE_CURSORS` | production (default True) | Neon transaction pooling |
| `DB_CONN_MAX_AGE` | production (default 60) | pool lifetime, `CONN_HEALTH_CHECKS=True` |
| `SECURE_SSL_REDIRECT` | production (True) | HTTPS redirect |
| `SECURE_HSTS_SECONDS` | production (3600) | HSTS |
| `TRUST_PROXY_SSL_HEADER` | production (False) | `X-Forwarded-Proto` behind a trusted proxy |
| `GROQ_API_KEY` / `GROQ_AI_MODEL` | apps/ai/views.py | AI analytics (503 without key; default model `openai/gpt-oss-120b`) |
| `DJANGO_SETTINGS_MODULE` | manage.py/wsgi/asgi | settings selection |

Frontend (bundled): `VITE_API_URL` (origin, no `/api`), `VITE_API_TIMEOUT_MS` (default 20,000 ms).

**Storage:** WhiteNoise static; production media via `apps.core.storage.DatabaseMediaStorage` → `UploadedImage` (run `migrate` then `preserve_uploads` when moving an existing server). Images capped at 5 MB; `DATA_UPLOAD_MAX_MEMORY_SIZE=16MB`. `TIME_ZONE=UTC`.

---

## 6. Cross-cutting behavior

**Throttles** (test settings disable/inflate them): global anon `100/hour`; `ticket_verification` 15/min; `student_verification` 15/min; `account_activation` 8/hour (also used by `seasons/redeem/`); `ai_ask` 60/hour/user.

**Errors:** custom handler maps `IntegrityError` → **409**; `Conflict(APIException)` → 409; retired endpoints → **410**; season-gate violations → 403 (`SEASON_ACCESS_REQUIRED`/`SEASON_NOT_OPEN`) or 409 (writes in wrong stage).

**Audit:** `AuditMiddleware` writes an `AuditLog` for POST/PUT/PATCH/DELETE on `/api/` **except** `/api/auth/`, `/api/seasons/`, `/api/ai/` (the AI endpoint logs its own `AI_ASK` row). Never passwords, tokens, or request bodies.

**Idempotency/concurrency:** `PointsTransaction.source_key` makes point awards retry-safe; event/season/ticket/result writes use `select_for_update` inside `transaction.atomic` (**PostgreSQL required** — SQLite tests skip these).

**No Django signals exist** — counters like `House.total_points` and `member_count` are maintained inline in serializers/operations.

**Text limits:** `apps/core/text_limits.py` (`TEXT_LIMITS`: description 3000, rules 3000, prizes 1000, house description 1000, bio 500, default 2000) enforced by `LimitedModelSerializer`, exposed at `GET /api/admin/field-limits/`.

**Management commands:** `seed_houses` (idempotent five houses), `preserve_uploads` (file → DB media copy).

**Tests:** `manage.py test --settings=config.settings.test` (in-memory SQLite); `--settings=config.settings.test_postgres` + `TEST_DATABASE_URL` for PostgreSQL (creates/drops a temp DB). Frontend has no unit-test runner — `npm run lint` + `npm run build`.

---

## 7. Quick examples

```powershell
# Login
curl -X POST http://localhost:8000/api/auth/login/ -H "Content-Type: application/json" `
     -d '{"student_id":"2026-12345","password":"..."}'

# Authenticated read
curl http://localhost:8000/api/seasons/access/ -H "Authorization: Bearer <access>"

# Register for an event (empty body)
curl -X POST http://localhost:8000/api/events/3/register/ -H "Authorization: Bearer <access>"

# Ask the AI analytics
curl -X POST http://localhost:8000/api/ai/ask/ -H "Authorization: Bearer <admin-access>" `
     -H "Content-Type: application/json" -d '{"message":"attendance by house"}'
```
