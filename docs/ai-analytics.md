# Admin AI analytics ("ask your data")

The admin dashboard includes an **Ask your data** box. An administrator types a plain-language question about the campus records, and the system replies with a number computed from the database, the breakdown rows behind it, and the exact query that produced it.

Example questions:

- "How many valid check-ins so far?"
- "Which house is leading on points?"
- "How many students are in Grade 11?"

## What the language model is allowed to do

The security model is deliberately narrow: **the model translates; Django calculates.**

1. The question is sent to Groq (`openai/gpt-oss-120b` by default, overridable with `GROQ_AI_MODEL`) with a prompt generated from the fixed metric catalog in `backend/apps/ai/views.py`.
2. The model must reply with a JSON *QuerySpec*: `{"metric", "group_by", "filters"}` using only the allowlisted enum values listed below. It never emits SQL, never sees raw ids, and never computes a number.
3. `execute()` validates the spec against `METRICS`. Anything unknown — an unlisted metric, a grouping the metric does not support, a filter key or value outside the allowlist — is rejected with a 400-style validation message, which is returned to the admin as an unanswerable response rather than an error.
4. Only then does Django run real ORM aggregates. Every figure in the answer comes from the database.

Season scoping and point validity are applied by the backend (`SeasonManager`, `effective_points()`), never by the model's filters.

## Metric catalog

| Metric | Aggregate | Group by | Filters |
| --- | --- | --- | --- |
| `attendance` | count | house, event, program, year_level | is_valid, house_name, event_contains, program, year_level, event_status |
| `points` | sum (approved, non-reversed only) | house, transaction_type, event | house_name, transaction_type, event_contains |
| `registrations` | count | status, event, house | status, house_name, event_contains |
| `students` | count (current season) | house, program, year_level | house_name, program, year_level, is_active |
| `events` | count (current season) | status, category | event_status, category |
| `house_standings` | leaderboard totals | — (no grouping) | none |

Choice values the model may use: `transaction_type` (PARTICIPATION, PERFORMANCE, MANUAL_ADJUSTMENT, PENALTY, BONUS), `event_status` (DRAFT, PUBLISHED, ONGOING, COMPLETED, CANCELLED), `status` for registrations (REGISTERED, WAITLISTED, ATTENDED, CANCELLED, NO_SHOW). House names are resolved to ids server-side by exact (case-insensitive) name; an unknown house returns the list of real house names so the model can correct itself on a retry.

## Endpoint

`POST /api/ai/ask/` with `{"message": "..."}` (maximum 400 characters).

- **Permission:** school administrators only (`IsSchoolAdmin`). Students receive 403; anonymous requests receive 401.
- **Throttle:** the `ai_ask` rate-limit scope — 60 requests per hour per user in normal settings (raised in test settings so suites do not trip it).
- **Answerable response (200):**

  ```json
  {
    "answerable": true,
    "question": "How many valid check-ins so far?",
    "query": {"metric": "attendance", "aggregate": "count", "group_by": null, "filters": {"is_valid": true}},
    "total": 42,
    "rows": [{"label": "Total", "value": 42}],
    "scope": "School Year 2026–2027"
  }
  ```

- **Unanswerable response (200):** `{"answerable": false, "question": "...", "message": "..."}` — used for questions outside the catalog and for specs that fail validation. This is a reported outcome, not an error.
- **Unavailable (503):** missing `GROQ_API_KEY` or a Groq/network failure.

## Audit trail

Every question writes exactly one `AuditLog` row with `action="AI_ASK"`, `resource_type="AI"`, the question text in `description`, and the executed spec in `changes["query"]`. Successes are recorded as `SUCCESS`, 503s as `FAILURE`. The shared request-audit middleware skips `/api/ai/` (`backend/apps/analytics/audit.py`) so the question is not double-logged without its text.

## Frontend

`frontend/src/components/admin/AskPanel.tsx` renders the box on `frontend/src/pages/admin/DashboardPage.tsx`. It posts through the shared `useWrite()` mutation, shows the total and grouped rows, prints the `query` object in a code block, and renders the unanswerable `message` inline. There is no chat history and no conversation context — each question stands alone.

## Configuration

| Variable | Purpose |
| --- | --- |
| `GROQ_API_KEY` | Groq API key. Without it the endpoint returns 503. |
| `GROQ_AI_MODEL` | Optional model override; defaults to `openai/gpt-oss-120b`. Verify the model exists on your Groq key before changing it — decommissioned models return 404 and the endpoint reports 503. |

The `groq` package is pinned in `backend/requirements.txt`.

## Tests

`backend/apps/ai/tests.py` covers the trust boundary (`parse_spec`), spec validation in `execute()`, correct database totals for each metric (including exclusion of reversed and unapproved points), permission checks, the single audit entry, and the 503 paths. The tests mock `apps.ai.views.translate`, so they never call Groq:

```powershell
.\venv\Scripts\python.exe manage.py test apps.ai.tests --settings=config.settings.test
```

## Extending the catalog

To answer a new kind of question, add an entry to `METRICS` in `backend/apps/ai/views.py`: a description, an aggregate, the allowed `filters` and `groups` tuples, and a `build` function that returns `(aggregate, queryset, group_expressions)`. The translator prompt is generated from `METRICS`, so the model is offered only what `execute()` can actually run — there is no separate prompt list to keep in sync. Add a test alongside the existing metric tests.
