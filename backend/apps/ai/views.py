"""Administrator "ask your data" analytics.

Security model:
- The language model only translates the question into a QuerySpec of
  allowlisted enums. It never emits SQL and never calculates numbers.
- execute() validates the spec against the fixed METRICS catalog below and
  runs ORM aggregates; every returned figure comes from the database.
- Season scoping comes from the model managers (SeasonManager) and from
  effective_points(), not from anything the model outputs.
"""
import json
from django.db.models import Count, F, Sum, Value
from django.db.models.functions import Coalesce
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from decouple import config
from apps.core.permissions import IsSchoolAdmin
from apps.attendance.models import Attendance
from apps.events.models import Event, EventRegistration
from apps.houses.models import House
from apps.results.models import PointsTransaction
from apps.users.models import User
from apps.analytics.console import effective_points, houses_with_totals
from apps.analytics.models import AuditLog


class AskThrottle(UserRateThrottle):
    scope = "ai_ask"


class Unparseable(Exception):
    """The model did not return a usable query spec."""


# ── Spec validation helpers ─────────────────────────────────────────────────

def _require_str(filters, key, max_length=60):
    value = str(filters[key]).strip()
    if not value or len(value) > max_length:
        raise ValidationError(f"'{key}' must be a short piece of text.")
    return value


def _require_int(filters, key):
    try:
        value = int(filters[key])
    except (TypeError, ValueError):
        raise ValidationError(f"'{key}' must be a whole number.")
    if value < 1:
        raise ValidationError(f"'{key}' must be a positive number.")
    return value


def _require_bool(filters, key):
    value = filters[key]
    if not isinstance(value, bool):
        raise ValidationError(f"'{key}' must be true or false.")
    return value


def _require_choice(filters, key, choices):
    allowed = [value for value, _label in choices]
    value = str(filters[key]).strip().upper()
    if value not in allowed:
        raise ValidationError(f"'{key}' must be one of: {', '.join(allowed)}.")
    return value


def _house_id(filters):
    """Resolve a house name to an id — the model never supplies raw ids."""
    name = _require_str(filters, "house_name")
    house = House.objects.filter(name__iexact=name).first()
    if not house:
        names = ", ".join(House.objects.filter(is_active=True).values_list("name", flat=True))
        raise ValidationError(f"No house named '{name}'. Houses in this system: {names or 'none yet'}.")
    return house.pk


# ── Metric builders: each returns (aggregate, queryset, group expressions) ──

def _attendance_query(filters, _group_by):
    qs = Attendance.objects.all()
    if "is_valid" in filters:
        qs = qs.filter(is_valid=_require_bool(filters, "is_valid"))
    if "house_name" in filters:
        qs = qs.filter(user__house_id=_house_id(filters))
    if "event_contains" in filters:
        qs = qs.filter(event__title__icontains=_require_str(filters, "event_contains"))
    if "program" in filters:
        qs = qs.filter(user__program=_require_str(filters, "program"))
    if "year_level" in filters:
        qs = qs.filter(user__year_level=_require_int(filters, "year_level"))
    if "event_status" in filters:
        qs = qs.filter(event__status=_require_choice(filters, "event_status", Event.STATUS_CHOICES))
    return Count("id"), qs, {
        "house": Coalesce("user__house__name", Value("Unassigned")),
        "event": F("event__title"),
        "program": F("user__program"),
        "year_level": F("user__year_level"),
    }


def _points_query(filters, _group_by):
    qs = effective_points()
    if "house_name" in filters:
        qs = qs.filter(house_id=_house_id(filters))
    if "transaction_type" in filters:
        qs = qs.filter(transaction_type=_require_choice(filters, "transaction_type",
                                                        PointsTransaction.TRANSACTION_TYPE_CHOICES))
    if "event_contains" in filters:
        qs = qs.filter(event__title__icontains=_require_str(filters, "event_contains"))
    return Sum("points"), qs, {
        "house": Coalesce("house__name", Value("Unassigned")),
        "transaction_type": F("transaction_type"),
        "event": Coalesce("event__title", Value("No linked event")),
    }


def _registrations_query(filters, _group_by):
    qs = EventRegistration.objects.all()
    if "status" in filters:
        qs = qs.filter(status=_require_choice(filters, "status", EventRegistration.STATUS_CHOICES))
    if "house_name" in filters:
        qs = qs.filter(user__house_id=_house_id(filters))
    if "event_contains" in filters:
        qs = qs.filter(event__title__icontains=_require_str(filters, "event_contains"))
    return Count("id"), qs, {
        "status": F("status"),
        "event": F("event__title"),
        "house": Coalesce("user__house__name", Value("Unassigned")),
    }


def _students_query(filters, _group_by):
    from apps.seasons.scope import current_season
    qs = User.objects.filter(role="STUDENT")
    season = current_season()
    if season:
        qs = qs.filter(season_memberships__season=season)
    if "house_name" in filters:
        qs = qs.filter(house_id=_house_id(filters))
    if "program" in filters:
        qs = qs.filter(program=_require_str(filters, "program"))
    if "year_level" in filters:
        qs = qs.filter(year_level=_require_int(filters, "year_level"))
    if "is_active" in filters:
        qs = qs.filter(is_active=_require_bool(filters, "is_active"))
    return Count("id", distinct=True), qs, {
        "house": Coalesce("house__name", Value("Unassigned")),
        "program": F("program"),
        "year_level": F("year_level"),
    }


def _events_query(filters, _group_by):
    qs = Event.objects.all()
    if "event_status" in filters:
        qs = qs.filter(status=_require_choice(filters, "event_status", Event.STATUS_CHOICES))
    if "category" in filters:
        qs = qs.filter(category__name__icontains=_require_str(filters, "category"))
    return Count("id"), qs, {
        "status": F("status"),
        "category": F("category__name"),
    }


def _house_standings_query(filters, _group_by):
    if filters:
        raise ValidationError("house_standings does not accept filters.")
    return None, None, None


# The fixed catalog. The translator prompt is generated from this, so the
# model can only ever be offered what execute() can actually run.
METRICS = {
    "attendance": {
        "description": "Recorded event check-ins (attendance rows).",
        "aggregate": "count",
        "filters": ("is_valid", "house_name", "event_contains", "program", "year_level", "event_status"),
        "groups": ("house", "event", "program", "year_level"),
        "build": _attendance_query,
    },
    "points": {
        "description": "Awarded points: only approved, non-reversed transactions in the current championship scope.",
        "aggregate": "sum",
        "filters": ("house_name", "transaction_type", "event_contains"),
        "groups": ("house", "transaction_type", "event"),
        "build": _points_query,
    },
    "registrations": {
        "description": "Event registrations (registered, waitlisted, attended, cancelled, no show).",
        "aggregate": "count",
        "filters": ("status", "house_name", "event_contains"),
        "groups": ("status", "event", "house"),
        "build": _registrations_query,
    },
    "students": {
        "description": "Student accounts in the current season.",
        "aggregate": "count",
        "filters": ("house_name", "program", "year_level", "is_active"),
        "groups": ("house", "program", "year_level"),
        "build": _students_query,
    },
    "events": {
        "description": "Events in the current season.",
        "aggregate": "count",
        "filters": ("event_status", "category"),
        "groups": ("status", "category"),
        "build": _events_query,
    },
    "house_standings": {
        "description": "Current house leaderboard with total points per house.",
        "aggregate": "none",
        "filters": (),
        "groups": (),
        "build": _house_standings_query,
    },
}


def _scope_name():
    from apps.seasons.scope import current_season
    season = current_season()
    return season.name if season else None


def _aggregate_rows(qs, group_by, group_exprs, aggregate):
    """Run the aggregate and return (total, rows). No model output involved."""
    if group_by is None:
        value = qs.aggregate(value=aggregate)["value"] or 0
        return int(value), [{"label": "Total", "value": int(value)}]
    rows = qs.annotate(_g=group_exprs[group_by]).values("_g").annotate(
        value=aggregate).order_by()
    result = [{"label": str(row["_g"]) if row["_g"] not in (None, "") else "Unassigned",
               "value": int(row["value"] or 0)} for row in rows]
    result.sort(key=lambda row: (-row["value"], row["label"]))
    return sum(row["value"] for row in result), result[:50]


def execute(spec):
    """Validate a QuerySpec against the catalog and run it. Raises 400s."""
    if not isinstance(spec, dict):
        raise ValidationError("The query specification must be an object.")
    metric = spec.get("metric")
    if metric not in METRICS:
        raise ValidationError(f"Unknown metric '{metric}'.")
    cfg = METRICS[metric]
    group_by = spec.get("group_by")
    if group_by is not None and group_by not in cfg["groups"]:
        raise ValidationError(f"Cannot group '{metric}' by '{group_by}'. "
                             f"Allowed: {', '.join(cfg['groups']) or 'no grouping'}.")
    filters = spec.get("filters") or {}
    if not isinstance(filters, dict):
        raise ValidationError("'filters' must be an object.")
    unknown = [key for key in filters if key not in cfg["filters"]]
    if unknown:
        raise ValidationError(f"Unsupported filter(s) for '{metric}': {', '.join(unknown)}. "
                             f"Allowed: {', '.join(cfg['filters']) or 'none'}.")

    if metric == "house_standings":
        total, rows = _standings_rows()
    else:
        aggregate, qs, group_exprs = cfg["build"](filters, group_by)
        total, rows = _aggregate_rows(qs, group_by, group_exprs, aggregate)
    return {
        "query": {"metric": metric, "aggregate": cfg["aggregate"],
                  "group_by": group_by, "filters": filters},
        "total": total,
        "rows": rows,
        "scope": _scope_name(),
    }


def _standings_rows():
    rows = [{"label": house.name, "value": int(house.actual_points)}
            for house in houses_with_totals()]
    return sum(row["value"] for row in rows), rows


# ── Translation (the only step the language model takes part in) ───────────

def _translator_prompt():
    lines = [
        "You translate one question about the ACLCxp campus system into a JSON "
        "query specification. You never calculate or estimate numbers.",
        "Reply with JSON only: no markdown, no commentary.",
        'Schema: {"metric": "<metric below>", "group_by": <group_by value or null>, '
        '"filters": {<filter keys allowed for that metric>}}',
        'If the question cannot be answered from the metrics below, reply exactly: '
        '{"metric": null, "unsupported": true}',
        "Filters are optional. Only include filter keys the question clearly asks for, "
        "and only with values it names.",
        "",
        "Metrics:",
    ]
    for name, cfg in METRICS.items():
        lines.append(
            f"- {name}: {cfg['description']} Aggregate={cfg['aggregate']}. "
            f"group_by choices: {', '.join(cfg['groups']) or 'no grouping (group_by must be null)'}. "
            f"Allowed filter keys: {', '.join(cfg['filters']) or 'none'}.")
    lines += [
        "",
        "Allowed filter values:",
        "- transaction_type: PARTICIPATION, PERFORMANCE, MANUAL_ADJUSTMENT, PENALTY, BONUS",
        "- event_status: DRAFT, PUBLISHED, ONGOING, COMPLETED, CANCELLED",
        "- status (registrations only): REGISTERED, WAITLISTED, ATTENDED, CANCELLED, NO_SHOW",
        "- house_name: an exact house name such as Azul",
        "- event_contains: a partial event title",
        "- category: a partial event category name such as Sport",
        "- program: an exact program code; year_level: a positive whole number",
        "- is_valid / is_active: true or false",
        "",
        "Season scope and point validity are applied automatically — never express "
        "them as filters, and never invent filter keys or values.",
    ]
    return "\n".join(lines)


TRANSLATOR_PROMPT = _translator_prompt()


def _strip_fences(text):
    lines = [line for line in text.strip().splitlines()
             if not line.strip().startswith("```")]
    return "\n".join(lines).strip()


def parse_spec(text):
    """Pull a JSON object out of the model reply, tolerating code fences."""
    cleaned = _strip_fences(text if isinstance(text, str) else "")
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise Unparseable()
    try:
        spec = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError:
        raise Unparseable()
    if not isinstance(spec, dict):
        raise Unparseable()
    if spec.get("unsupported") or spec.get("metric") is None:
        return None
    return spec


def translate(message, api_key):
    from groq import Groq
    client = Groq(api_key=api_key)
    completion = client.chat.completions.create(
        model=config("GROQ_AI_MODEL", default="openai/gpt-oss-120b"),
        messages=[{"role": "system", "content": TRANSLATOR_PROMPT},
                  {"role": "user", "content": message}],
        max_tokens=600,
        temperature=0,
    )
    spec = parse_spec(completion.choices[0].message.content)
    if spec is not None and not isinstance(spec, dict):
        raise Unparseable()
    return spec


def _detail_text(detail):
    if isinstance(detail, dict):
        return "; ".join(f"{key}: {_detail_text(value)}" for key, value in detail.items())
    if isinstance(detail, (list, tuple)):
        return " ".join(str(item) for item in detail)
    return str(detail)


_UNANSWERABLE = ("I can't answer that from the records available. Try asking about "
                 "attendance, points, registrations, students, events, or house standings.")


@api_view(["POST"])
@permission_classes([IsSchoolAdmin])
@throttle_classes([AskThrottle])
def ask(request):
    """Translate a question, run it against the database, show the query."""
    message = str(request.data.get("message") or "").strip()
    if not message:
        return Response({"detail": "Enter a question."}, status=status.HTTP_400_BAD_REQUEST)
    if len(message) > 400:
        return Response({"detail": "Question is too long (400 characters maximum)."},
                        status=status.HTTP_400_BAD_REQUEST)
    api_key = config("GROQ_API_KEY", default=None)
    if not api_key:
        return Response({"detail": "AI analytics is not configured."},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE)

    spec = None
    code = status.HTTP_200_OK
    try:
        spec = translate(message, api_key)
        if spec is None:
            payload = {"answerable": False, "question": message, "message": _UNANSWERABLE}
        else:
            payload = {"answerable": True, "question": message, **execute(spec)}
    except (Unparseable, ValidationError) as exc:
        payload = {"answerable": False, "question": message,
                   "message": _detail_text(getattr(exc, "detail", exc)) or _UNANSWERABLE}
    except Exception:
        payload = {"detail": "AI analytics is unavailable right now. Please try again."}
        code = status.HTTP_503_SERVICE_UNAVAILABLE

    # One audit entry per question, including the question itself. The request
    # middleware skips /api/ai/ so this is the only record written.
    AuditLog.objects.create(
        user=request.user, user_email=request.user.email or "", user_role=request.user.role,
        action="AI_ASK", resource_type="AI",
        status="SUCCESS" if code < 400 else "FAILURE",
        description=f"AI analytics question: {message}",
        changes={"query": spec} if spec else None,
        request_method="POST", request_path=request.path[:500],
        error_message="" if code < 400 else "AI service unavailable",
    )
    return Response(payload, status=code)