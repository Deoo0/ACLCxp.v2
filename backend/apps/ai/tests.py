from unittest import mock

from django.test import TestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.seasons.testing import active_season, enroll_student
from apps.users.models import User
from apps.houses.models import House
from apps.events.models import Event, EventCategory, EventRegistration
from apps.attendance.models import Attendance
from apps.results.models import PointsTransaction
from apps.analytics.models import AuditLog

from .views import Unparseable, execute, parse_spec


class SpecTranslationTests(TestCase):
    """parse_spec is the only trust boundary around raw model output."""

    def test_fenced_json_is_accepted(self):
        self.assertEqual(parse_spec('```json\n{"metric": "events", "group_by": null}\n```'),
                         {"metric": "events", "group_by": None})

    def test_unsupported_question_returns_none(self):
        self.assertIsNone(parse_spec('{"metric": null, "unsupported": true}'))

    def test_garbage_raises_unparseable(self):
        for text in ("", "no json here", '{"metric": "events"', '{"group_by":}'):
            with self.assertRaises(Unparseable, msg=text):
                parse_spec(text)

    def test_non_object_json_raises_unparseable(self):
        with self.assertRaises(Unparseable):
            parse_spec('["events"]')


class ExecuteSpecTests(TestCase):
    def setUp(self):
        active_season()
        self.house = House.objects.create(name="Azul", color_code="#123456")
        self.other_house = House.objects.create(name="Cahel", color_code="#654321")
        self.admin = User.objects.create_user("ADMIN", "SafePassword!123",
                                              email="admin@gmail.com", year_level=1, role="ADMIN")
        self.student = User.objects.create_user("STUDENT", "SafePassword!123",
                                                email="student@gmail.com", year_level=1,
                                                role="STUDENT", house=self.house)
        enroll_student(self.student)
        category = EventCategory.objects.create(name="Sport", slug="sport")
        self.event = Event.objects.create(
            title="Chess", slug="chess", description="Tournament", category=category,
            organizer=self.admin, event_date="2026-12-01", start_time="10:00",
            venue="Hall", capacity=10, status="ONGOING")
        EventRegistration.objects.create(user=self.student, event=self.event)
        Attendance.objects.create(event=self.event, user=self.student, scanned_by=self.admin)
        PointsTransaction.objects.create(user=self.student, house=self.house, points=5,
                                         transaction_type="PARTICIPATION", reason="Attended Chess")
        # Reversed and unapproved awards must never appear in a total.
        PointsTransaction.objects.create(user=self.student, house=self.other_house, points=70,
                                         transaction_type="MANUAL_ADJUSTMENT", reason="Approved")
        # Reversed and unapproved awards must never appear in a total.
        PointsTransaction.objects.create(user=self.student, house=self.other_house, points=100,
                                         transaction_type="MANUAL_ADJUSTMENT", reason="Reversed",
                                         is_reversed=True)
        PointsTransaction.objects.create(user=self.student, house=self.other_house, points=50,
                                         transaction_type="BONUS", reason="Not approved",
                                         is_approved=False)

    def test_attendance_grouped_by_house_comes_from_the_database(self):
        result = execute({"metric": "attendance", "group_by": "house", "filters": {}})
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["rows"], [{"label": "Azul", "value": 1}])
        self.assertEqual(result["scope"], "Test active season")

    def test_points_total_excludes_reversed_and_unapproved(self):
        result = execute({"metric": "points", "group_by": None, "filters": {}})
        # 5 + 70 approved; the reversed 100 and unapproved 50 must not count.
        self.assertEqual(result["total"], 75)

    def test_points_filtered_by_house_name_is_case_insensitive(self):
        result = execute({"metric": "points", "group_by": None,
                          "filters": {"house_name": "cahel"}})
        self.assertEqual(result["total"], 70)

    def test_unknown_house_is_rejected_with_available_names(self):
        with self.assertRaises(ValidationError) as caught:
            execute({"metric": "points", "group_by": None,
                     "filters": {"house_name": "Nonexistent"}})
        self.assertIn("Azul", str(caught.exception.detail))

    def test_unknown_metric_group_and_filters_are_rejected(self):
        bad_specs = [
            {"metric": "passwords", "group_by": None, "filters": {}},
            {"metric": "attendance", "group_by": "password_hash", "filters": {}},
            {"metric": "attendance", "group_by": None, "filters": {"secret": 1}},
            {"metric": "house_standings", "group_by": None, "filters": {"house_name": "Azul"}},
            {"metric": "events", "group_by": "status", "filters": {"event_status": "OPEN"}},
            "not an object",
        ]
        for spec in bad_specs:
            with self.assertRaises(ValidationError, msg=spec):
                execute(spec)

    def test_house_standings_returns_the_leaderboard(self):
        result = execute({"metric": "house_standings", "group_by": None, "filters": {}})
        self.assertEqual(result["total"], 75)
        self.assertEqual(result["rows"], [{"label": "Cahel", "value": 70},
                                          {"label": "Azul", "value": 5}])


class AskEndpointTests(TestCase):
    def setUp(self):
        active_season()
        self.client = APIClient()
        self.admin = User.objects.create_user("ADMIN", "SafePassword!123",
                                              email="admin@gmail.com", year_level=1, role="ADMIN")
        self.student = User.objects.create_user("STUDENT", "SafePassword!123",
                                                email="student@gmail.com", year_level=1,
                                                role="STUDENT")
        enroll_student(self.student)
        category = EventCategory.objects.create(name="Sport", slug="sport")
        self.event = Event.objects.create(
            title="Chess", slug="chess", description="Tournament", category=category,
            organizer=self.admin, event_date="2026-12-01", start_time="10:00",
            venue="Hall", capacity=10, status="ONGOING")
        AuditLog.objects.all().delete()

    def ask(self, message, user=None):
        self.client.force_authenticate(user)
        return self.client.post("/api/ai/ask/", {"message": message}, format="json")

    def test_only_admins_can_ask(self):
        for identity, expected in ((None, 401), (self.student, 403)):
            response = self.ask("How many events?", identity)
            self.assertEqual(response.status_code, expected, identity)
        self.assertEqual(AuditLog.objects.filter(action="AI_ASK").count(), 0)

    def test_question_is_required_and_bounded(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post("/api/ai/ask/", {}, format="json").status_code, 400)
        self.assertEqual(self.ask("x" * 401, self.admin).status_code, 400)
        self.assertEqual(AuditLog.objects.filter(action="AI_ASK").count(), 0)

    @mock.patch("apps.ai.views.translate")
    def test_translated_spec_runs_and_is_audited_once(self, translate):
        translate.return_value = {"metric": "events", "group_by": "status", "filters": {}}
        response = self.ask("How many events are there?", self.admin)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["answerable"])
        self.assertEqual(response.data["total"], 1)
        self.assertEqual(response.data["rows"], [{"label": "ONGOING", "value": 1}])
        # The exact query that produced the number travels with the answer.
        self.assertEqual(response.data["query"],
                         {"metric": "events", "aggregate": "count",
                          "group_by": "status", "filters": {}})
        # One record, carrying the question — the request middleware skips /api/ai/.
        logs = AuditLog.objects.filter(action="AI_ASK")
        self.assertEqual(logs.count(), 1)
        self.assertIn("How many events are there?", logs.get().description)

    @mock.patch("apps.ai.views.translate")
    def test_unsupported_question_is_a_reported_not_an_error(self, translate):
        translate.return_value = None
        response = self.ask("What is the weather?", self.admin)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["answerable"])
        self.assertEqual(AuditLog.objects.get(action="AI_ASK").status, "SUCCESS")

    @mock.patch("apps.ai.views.translate")
    def test_malformed_spec_becomes_unanswerable_not_a_500(self, translate):
        translate.return_value = {"metric": "not_a_metric", "group_by": None, "filters": {}}
        response = self.ask("Anything at all?", self.admin)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["answerable"])
        self.assertIn("Unknown metric", response.data["message"])

    @mock.patch("apps.ai.views.translate")
    def test_model_failure_returns_503_and_is_logged_as_failure(self, translate):
        translate.side_effect = RuntimeError("groq is down")
        response = self.ask("How many events?", self.admin)
        self.assertEqual(response.status_code, 503)
        self.assertIn("detail", response.data)
        self.assertEqual(AuditLog.objects.get(action="AI_ASK").status, "FAILURE")

    @mock.patch("apps.ai.views.config", return_value=None)
    def test_missing_api_key_is_503(self, _config):
        response = self.ask("How many events?", self.admin)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(AuditLog.objects.filter(action="AI_ASK").count(), 0)