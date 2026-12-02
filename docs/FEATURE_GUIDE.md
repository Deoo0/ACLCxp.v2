# ACLCxp Feature Guide

A single reference for **what every feature does, the business rules it enforces, and where the code lives**. It summarizes the older per-feature docs so you do not have to open twelve files.

- For a beginner-friendly deep dive (architecture, data relationships, learning path), read [SYSTEM_OVERVIEW.md](SYSTEM_OVERVIEW.md).
- For setup, validation commands and deployment, read [GETTING_STARTED.md](GETTING_STARTED.md).
- For endpoints, models and environment variables, read [API_REFERENCE.md](API_REFERENCE.md).

**Rule of thumb:** older documents and code comments can describe earlier versions. When they disagree with the current routes, permissions, and implementation, follow the code.

---

## 1. Seasons — the main operating boundary

Everything student-facing is gated by the **current season** (Intramurals, IT Days, ACLC Week). Managed under **Admin → Seasons**.

- Lifecycle: **Draft → Registration → Active → Closed**. Only one season can be current. Dates are informational — an admin changes the stage explicitly.
- **Access fails closed.** No current season, or a Draft/Closed season, rejects student login and refresh; existing sessions are blocked from protected student data. Staff and admins can always sign in.
- **Registration stage:** students log in only to a restricted enrollment screen to redeem a ticket. Dashboard, QR pass, events, profile and attendance stay locked.
- **Active:** the workspace unlocks only for a membership that (a) belongs to the current season, (b) has a redeemed ticket for that season, (c) belongs to the same eligible roster student. An account or a membership row alone never grants access. Ticket status/ownership/eligibility is checked server-side on every protected request.
- **Closing is permanent** for access and operational writes — even for existing sessions — but deletes nothing.
- **Export ZIP:** JSON + CSVs + artwork + manifest (accounts, houses, categories, settings snapshots). Passwords and tokens are excluded. This is a reporting archive, **not** a database backup — there is no import/restore.
- **Purge:** requires typing the exact season name and confirming the export is saved; the server verifies the export still matches records/artwork. Removes season events, registrations, matchups, results, attendance, points, tickets, memberships, notifications, logs. **Retains** accounts, roster eligibility, house assignments, categories, portal settings, and the season record. Linked academic-year seasons cannot be purged.
- **Academic-year championship:** seasons in the same academic year (e.g. `2026-2027`) link Intramurals + ACLC Week permanently. Approved, non-reversed points rank houses/students across all opened seasons in that year. Original transactions are used — nothing is copied. House awards stay with the originally credited house. A new academic year starts fresh totals.
- Implementation: `SeasonMiddleware` + `valid_membership()`; `SeasonManager` auto-scopes `.objects` to the current season (`.all_objects` spans seasons). PostgreSQL row locks serialize lifecycle transitions.

**Code:** `backend/apps/seasons/` (incl. `test_access.py`), middleware in backend config; admin UI in the frontend seasons pages.

---

## 2. Accounts, roles and access

- Roles: **STUDENT, STAFF, ORGANIZER, ADMIN** (plus `is_superuser`). A Django "school admin" = role `ADMIN` or superuser — **`is_staff` alone does not grant admin powers** in the app.
- JWT auth: access token 1 h, refresh 7 days, rotation + blacklisting. Frontend retries once on 401 after refreshing.
- Profile self-edits are limited to `phone_number, contact_person, contact_number, bio, profile_photo`. Identity, academic fields, house, role, email and password changes require an admin.
- Admin password edits use Django validation + `set_password`; passwords are write-only. Changing email clears verification. Password reset revokes all JWT sessions for that user.
- **No self-service password reset by email** — the student UI directs students to the SSC Office.
- Legacy `/api/users/register/` returns **HTTP 410**; the current flow is ticket-based activation (below). Older TS types mentioning `FACILITATOR`/`HOUSE_LEADER` are remnants — ignore them.
- The support chat (`frontend/src/components/ui/SupportChat.tsx`) is a **local keyword FAQ**, not an AI backend. If the FAQ and code disagree, follow the code.

**Code:** `backend/apps/authentication/`, `backend/apps/users/`; frontend `src/services/auth.ts`.

---

## 3. Tickets and account activation

Two ways a student gets in:

### a) Ticket activation (default)
- Admin generates activation tickets (**Students & access → Activation tickets**), up to 500 per batch; Excel import accepts up to 5,000 rows (`ticket_number` column, 6- or 12-digit, keep cells as Text for leading zeros). QR tokens are generated server-side and downloadable as CSV.
- Scanner accepts either the **printed 6/12-digit number** or the **opaque QR token**. Number-only payloads are submitted as `ticket_number`; anything else as `qr_token`. Scanning never *creates* a ticket — the number must already exist, be available in the current season, and registration must be open or the season active.
- External QR generators must use **Text mode with only the number** (no URL prefix).
- **Re-download available tickets** exports original numbers + tokens for all still-available tickets in the current season — it never regenerates tokens.
- One redeemed ticket links to one account and one roster student; it cannot be replayed.

### b) Activate without a ticket (roster code)
For ticket-free events (IT/CS Days):
1. Import the official roster (**Admin → Users → Student roster**).
2. Verify the school ID against the roster → **Issue activation code** (admin-only, audited **without storing the code**).
3. The code is given only to that student and **expires in 24 hours**; issuing a new code or editing the roster record invalidates the old one.
4. Student opens **Activate account → Activate without a ticket**, enters student number + code, chooses Gmail + password.

A student number alone can never activate. This is staff identity verification — there is **no email OTP service**.

**Ticket requirements are per event** (`ticket_required`, default on for existing events) and **cannot change once active reservations or check-ins exist**. `registration_required` is a separate setting.

**Code:** tickets in `backend/apps/seasons/`/users flows; frontend activation pages `src/pages/auth/RegisterPage.tsx`; QA `frontend/scripts/ticket-qr-live-check.cjs`.

---

## 4. Student pass and attendance identity (two different QRs)

Do not confuse these:

| | **Ticket QR** | **Student pass QR** |
|---|---|---|
| Purpose | Redeem season access | Confirm identity for attendance |
| Where | Printed/generated activation ticket | Downloaded PNG card (nav → **QR Code**) |
| Lifetime | Redeemed once, bound to season | Persistent — **does not expire by age** |

- The pass payload is a signed account reference + per-account credential + credential version. It contains **no** name, student number, email or house — one `QRCode` record per account.
- Server validates signature, credential/version, active record, and active account. Admins revoke by disabling the record, changing `code_data`, or bumping the version.
- **Attendance preview receipt:** `POST /api/attendance/preview/` (with `token` or `student_id`) returns a signed `identity_proof` valid for **5 minutes**; attendance submissions must include it. This is what expires — not the downloaded card.
- Staff always see name/student number/house in a confirmation dialog and must explicitly confirm (cards can be copied — trust the server preview, not the card). Cancel gets initial focus; Escape cancels.
- Scanning requires internet — there is no offline scanning.

**Leaderboard visibility:** **Portal settings → Reveal leaderboard houses** = `Hidden` or `Revealed` (default Revealed). Hidden mode returns only neutral positional labels, ranks and real approved points — no names, logos, colors, mottos or member counts. Admin standings stay identified. This hides the scoreboard, not house membership.

**Code:** `backend/apps/users/` (QR records), `backend/apps/attendance/` preview flow; frontend `src/components/` pass card + admin dialogs.

---

## 5. Events and registration

- Lifecycle: **DRAFT → PUBLISHED/ANCELLED → ONGOING → COMPLETED**. Finalized events cannot be edited or reopened. Moving to ONGOING/COMPLETED is an explicit organizer action — there is no auto-scheduler.
- Only **future PUBLISHED** events accept registrations, within optional open/close timestamps. Cancellation is allowed before the event starts. Times are UTC (Django `TIME_ZONE`); **overnight events are not supported**.
- One registration per event/student (DB-unique). Re-registration after cancel reuses the row and rejoins the back of the queue. Retried requests neither consume nor release slots.
- **Capacity:** full events return 409 or waitlist. All capacity/counter changes lock the event row inside `transaction.atomic` — every writer must follow this; never edit counters directly. Cancelling a confirmed seat or raising capacity promotes by `registered_at` then ID. `waitlist_position` may have gaps.
- **Cumulative audience restrictions:** `allowed_programs`, `allowed_houses` (IDs), `allowed_year_levels` — empty/null = unrestricted. Eligibility cannot change while active registrations exist.
- **PRIVATE** events are visible only to owner/admin and take no registrations (invitations are not implemented). Published events cannot be hard-deleted; unused drafts can.
- Organizers manage only their own events; admins manage all. Category writes are admin-only.
- Lists return `{status, count, next, previous, data}` (page_size 20, cap 100). Registration actions return `{status:"success", data:...}`; 201 for new/reactivated, 200 for unchanged.

**Code:** `backend/apps/events/`; frontend admin events + `src/pages/student/EventsPage`.

---

## 6. Attendance — three admin views

**Admin → Attendance** (`/admin/attendance`) splits the work:

1. **Daily approval** (`?view=daily`) — pick the Philippine attendance date (Asia/Manila calendar day; future dates rejected), scan pass or find by student number, verify identity, approve eligible daily events. Results show approved/existing/skipped plus the next student's scan.
2. **Event check-in** (`?view=event`) — search ongoing per-event check-in events, verify student, see status/participation points/reservation requirements. Unavailable events disable check-in with an explanation.
3. **Records** (`?view=records`) — search + filters (event, archive/year, house, program, year level, status), CSV export of every matching row, void/restore **with a required reason**. Times display in Philippine time.

Core write path: `check_in()` creates attendance, updates the registration, increments counters, awards participation points, and records the scan log **in one transaction**; an existing valid attendance is reused (no double points). Corrections go through `correct_attendance()`.

Reporting counts `is_approved=True AND is_reversed=False`. `post_points()` uses unique `source_key` values (`attendance:{id}`, `result:{id}`) so retries are idempotent.

**Code:** `backend/apps/attendance/`, `backend/apps/analytics/` (reports); frontend `src/pages/admin/` attendance views.

---

## 7. Results, brackets and points

- **Manual points** (Admin → Points & results): idempotent awards/deductions using a UUID idempotency key, reversals, placement corrections. The ledger preserves history — corrections never erase rows.
- **Reporting rule:** approved and non-reversed only. `House.total_points` and stored ranks are **summaries** — rebuild them from the ledger, never "fix" them by editing the field alone. A house assignment change does **not** move past points.
- **Individual results** require valid attendance and are unique per event/student. Placements 1–3 award the event's configured values.
- **Brackets** (Admin → Matchups & Results → Matchups): manually configured winner-advancement. Each match has a unique round label; each side can be a house (+ optional team name), blank = *To be determined*, or a source match from the same event. **Pick match winner** completes the match and auto-resolves linked later-round slots (names, logos) — it awards **no** points and creates **no** placement. Correcting a winner requires clearing downstream results first; circular/cross-event links are rejected.
- **Final placements are published separately** in the Results tab — those award the points, and changing a bracket winner does **not** rewrite them (use placement correction).
- Brackets do not generate seedings or double-elimination routing.

**Code:** `backend/apps/competitions/`, points/ledger in `backend/apps/` results+points modules; frontend admin Matchups/Results tabs.

---

## 8. Admin console

React console backed by the same API (no mocks). Sections: Overview, Students & access, Roster, Tickets, Events, Houses, Attendance, Points & results, Portal settings, Audit.

- **Students & access:** search/pagination, identity/academic edits, house assign/remove, roles, enable/disable, password reset (revokes sessions). Filters: `role`, `house` (ID or `unassigned`), `program`, `year_level`, `is_active`, `search`.
- **Roster:** CSV template + atomic import up to 5,000 rows.
- **Archive:** `POST /api/events/{id}/archive/` (completed/cancelled only) and `POST /api/events/archive-year/`. Archiving is an **organizational view** — attendance, registrations, results, history and lifetime points remain intact; it does not reset leaderboards. Use the `archive=active|archived|all` filter to retrieve them. Requires migration `events/0003_event_archived_at`.
- **Deletion** (`DELETE /api/admin/users/{id}/`, `.../houses/{id}/`) is permanent and only for unused records — blocked when the record has registrations, attendance, scan logs, points, results or organized events (houses: no assigned accounts, points, results or audience references).
- **Portal settings** (announcement, support email, milestone size, leaderboard visibility, registration switch) are enforced **server-side**.
- **Audit trail** records actor, route and response status — never passwords, tokens or bodies. Exactly one `AuditLog` per AI question (see below).
- **Text limits** live in `backend/apps/core/text_limits.py` (`TEXT_LIMITS`: description 3,000; requirements 1,500; rules 3,000; prizes 1,000; bio 500; default 2,000). `/api/admin/field-limits/` tells the frontend the lengths. Action reasons cap at 1,000.
- Refresh model: writes invalidate related query families; other sessions refresh on focus and every 30 s (**polling, not WebSockets**). No email delivery or student notification inbox exists.

**Code:** `backend/apps/analytics/console.py`, `backend/apps/core/`; frontend `src/pages/admin/`.

---

## 9. Admin AI analytics — "ask your data"

Natural-language questions over admin data: **"the model translates; Django calculates."**

- The model replies only with a JSON **QuerySpec** `{metric, group_by, filters}` from allowlisted enums. It never emits SQL, never sees raw IDs, never computes numbers. Unknown values → an *unanswerable* response (not an error). Only then does Django run real ORM aggregates.
- Season scoping and point validity are applied backend-side, never by model filters.
- Metrics: `attendance`, `points`, `registrations`, `students`, `events`, `house_standings`.
- `POST /api/ai/ask/` with `{"message": ...}` (max 400 chars). Admin-only (students 403, anonymous 401). Throttle 60/hour/user. Needs `GROQ_API_KEY` (default model `GROQ_AI_MODEL` = `openai/gpt-oss-120b`); missing key → 503.
- One audit row per question (`action="AI_ASK"`). **No chat history** — every question stands alone.
- To extend: add an entry to `METRICS` in `backend/apps/ai/views.py`; the prompt is generated from it.

> Note: an older AI *chatbot* (`AIRecommendation`/`AIChatMessage`) was removed by migration `apps/ai/migrations/0002_remove_ai_models.py`. Its setup doc (`docs/AI_SETUP_CHATBOT.md`) has been removed too — recoverable from git history. The current support chat is the local keyword FAQ.

**Code:** `backend/apps/ai/` (views, tests); frontend `src/components/admin/AskPanel.tsx`.

---

## 10. Event photos and house teams

- **House teams** per event (Admin → Events → Create/Edit): each house appears once; team photo + members; separate from registrations and results. Empty section hides the public showcase.
- **Student dashboard showcase** auto-advances every 7 s across eligible published/ongoing events, pauses on hover/offscreen/hidden tab, respects reduced-motion.
- **Artwork/posters:** JPG/PNG up to 5 MB, optional **16:9 crop** (Apply crop before save). Served at `/media/events/<filename>`; URL variants accept `?width=320|640|1280` (never upscale, EXIF-aware, progressive JPEG).
- **Production storage:** `apps.core.storage.DatabaseMediaStorage` stores new artwork and house logos in the DB (`core_uploadedimage`) so uploads survive redeployments. Include that table in backups. Existing servers: `python manage.py migrate` then `python manage.py preserve_uploads`.
- The frontend resolves `/media/...` against `VITE_API_URL`.

**Code:** `backend/apps/events/` (EventTeam), `backend/apps/core/` (storage, `preserve_uploads`).

---

## 11. Performance behavior (what was optimized)

1. **Query policy** (`frontend/.../queryPolicy.ts`): 30 s polling for live summaries/standings/dashboard/attendance; 60 s for event lists; 5-min freshness without polling for settings; focus/reconnect refetch; writes invalidate related query families only (season transitions still invalidate broadly).
2. **Deferred scanner:** `html5-qrcode` loads only when the camera UI opens (scanner chunk ≈375 KB / 111 KB gzip).
3. **Summary queries:** resolved once — 7 queries instead of 11 — with partial indexes on `(season, user)` and `(season, house)`.
4. **Responsive images:** width variants + per-worker cache (32 variants, ≤512 KB, 1 h, process-local) and variant ETags.

Deploy needs `python manage.py migrate` (creates the two points indexes); no new dependencies.

---

## 12. Scale readiness (advisory, not implemented)

The former `docs/database-production-readiness.md` (removed; recoverable from git history) was a **proposed-work review** for ~5,000 students — recommendations, not guarantees. Its "current defect" claims (AllowAny default, placeholder views) are **superseded** by the current code; treat the rest as a backlog: DB constraints, index benchmarks, backup/PITR + restore rehearsal, load test with 5,000 synthetic students, retention policies, and never logging raw QR credentials.

---

## 13. Source documents

This guide consolidates the former per-feature and validation docs: `seasons.md`, `student-pass-and-leaderboard.md`, `events-registration-api.md`, `admin-console.md`, `ai-analytics.md`, `admin-attendance-usability.md`, `ticket-qr-validation.md`, `ticket-free-events.md`, `tournament-brackets.md`, `event-photos.md`, `performance-improvements.md`, `database-production-readiness.md`, `season-access-validation.md`, and `mobile-live-validation.md`.

They were removed to keep `docs/` small; recover any of them from git history if you need the original long-form detail or validation evidence. The one detailed doc still present is `free-testing-deployment.md` (full deployment walkthrough).
