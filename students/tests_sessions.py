from datetime import timedelta, datetime, time
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from tutors.models import TutorProfile
from catalog.models import Subject
from courses.models import GroupCourse, CourseSubscription, CourseSession


class StudentSessionsApiTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.student = User.objects.create_user(phone="+998991234568")
        self.tutor_user = User.objects.create_user(phone="+998901112234")
        self.tutor_profile = TutorProfile.objects.create(user=self.tutor_user, first_name="Ali", last_name="Tutor")
        self.subject = Subject.objects.create(name="English")

        self.course = GroupCourse.objects.create(
            tutor=self.tutor_profile,
            subject=self.subject,
            course_type=GroupCourse.CourseType.GROUP,
            title="Group English",
            description="",
            levels=[],
            duration_months=GroupCourse.DurationMonths.THREE,
            lessons_per_week=2,
            lesson_duration_minutes=60,
            max_students=10,
            min_students=2,
            monthly_price_uzs=100_000,
            status=GroupCourse.Status.PUBLISHED,
        )

        today = timezone.now().date()
        self.sub = CourseSubscription.objects.create(
            course=self.course,
            student=self.student,
            start_date=today,
            end_date=today + timedelta(days=90),
            current_period_start=today,
            current_period_end=today + timedelta(days=30),
            monthly_price_uzs=100_000,
            status=CourseSubscription.Status.ACTIVE,
        )

        self.individual_course = GroupCourse.objects.create(
            tutor=self.tutor_profile,
            subject=self.subject,
            course_type=GroupCourse.CourseType.INDIVIDUAL,
            title="Individual English",
            description="",
            levels=[],
            duration_months=GroupCourse.DurationMonths.THREE,
            lessons_per_week=2,
            lesson_duration_minutes=60,
            max_students=1,
            min_students=1,
            monthly_price_uzs=150_000,
            status=GroupCourse.Status.PUBLISHED,
        )
        self.individual_sub = CourseSubscription.objects.create(
            course=self.individual_course,
            student=self.student,
            start_date=today,
            end_date=today + timedelta(days=90),
            current_period_start=today,
            current_period_end=today + timedelta(days=30),
            monthly_price_uzs=150_000,
            status=CourseSubscription.Status.ACTIVE,
        )

        self.client = APIClient()
        self.client.force_authenticate(self.student)

    def test_sessions_grouped_by_day_includes_individual_and_group_courses(self):
        tz = ZoneInfo("Asia/Tashkent")
        utc = ZoneInfo("UTC")

        # Make both sessions land on the same local date deterministically.
        base_local_date = timezone.now().astimezone(tz).date() + timedelta(days=1)
        individual_start = datetime.combine(base_local_date, time(10, 0), tzinfo=tz).astimezone(utc)
        individual_end = individual_start + timedelta(minutes=60)
        CourseSession.objects.create(
            course=self.individual_course,
            session_number=1,
            start_at=individual_start,
            end_at=individual_end,
            status=CourseSession.Status.SCHEDULED,
            room_uuid="room-uuid-ind-1",
            title="",
            description="",
        )

        sess_start = datetime.combine(base_local_date, time(12, 0), tzinfo=tz).astimezone(utc)
        sess_end = sess_start + timedelta(minutes=60)
        CourseSession.objects.create(
            course=self.course,
            session_number=1,
            start_at=sess_start,
            end_at=sess_end,
            status=CourseSession.Status.SCHEDULED,
            room_uuid="room-uuid-1",
            title="",
            description="",
        )

        expected_local_date = base_local_date.isoformat()

        res = self.client.get(
            "/v1/students/me/sessions",
            {"limit": 50, "offset": 0},
            HTTP_X_TIMEZONE="Asia/Tashkent",
        )
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()

        self.assertIn("items", body)
        self.assertGreaterEqual(len(body["items"]), 1)
        self.assertEqual(body["timezone"], "Asia/Tashkent")

        day = body["items"][0]
        self.assertEqual(day["date"], expected_local_date)
        self.assertIn("sessions", day)

        types = {s["type"] for s in day["sessions"]}
        self.assertIn("individual", types)
        self.assertIn("group", types)

        # Ensure UTC timestamps have Z
        for s in day["sessions"]:
            self.assertTrue(str(s["startAtUTC"]).endswith("Z"))
            self.assertTrue(str(s["endAtUTC"]).endswith("Z"))

    def test_filter_range_excludes_outside(self):
        now_utc = timezone.now().astimezone(ZoneInfo("UTC"))
        future_start = now_utc + timedelta(days=10)
        future_end = future_start + timedelta(minutes=60)
        CourseSession.objects.create(
            course=self.course,
            session_number=99,
            start_at=future_start,
            end_at=future_end,
            status=CourseSession.Status.SCHEDULED,
            room_uuid="room-uuid-future",
            title="",
            description="",
        )

        today_local = timezone.now().astimezone(ZoneInfo("Asia/Tashkent")).date()
        res = self.client.get(
            "/v1/students/me/sessions",
            {"from": today_local.isoformat(), "to": (today_local + timedelta(days=2)).isoformat()},
            HTTP_X_TIMEZONE="Asia/Tashkent",
        )
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual(body["totalSessions"], 0)
        self.assertEqual(body["items"], [])

    def test_status_history_returns_only_completed(self):
        tz = ZoneInfo("Asia/Tashkent")
        utc = ZoneInfo("UTC")

        base_local_date = timezone.now().astimezone(tz).date() - timedelta(days=3)
        past_start = datetime.combine(base_local_date, time(10, 0), tzinfo=tz).astimezone(utc)
        past_end = past_start + timedelta(minutes=60)
        future_local_date = timezone.now().astimezone(tz).date() + timedelta(days=3)
        future_start = datetime.combine(future_local_date, time(10, 0), tzinfo=tz).astimezone(utc)
        future_end = future_start + timedelta(minutes=60)

        s_completed = CourseSession.objects.create(
            course=self.course,
            session_number=11,
            start_at=past_start,
            end_at=past_end,
            status=CourseSession.Status.COMPLETED,
            room_uuid="room-uuid-completed",
            title="",
            description="",
        )
        CourseSession.objects.create(
            course=self.course,
            session_number=12,
            start_at=future_start,
            end_at=future_end,
            status=CourseSession.Status.SCHEDULED,
            room_uuid="room-uuid-future2",
            title="",
            description="",
        )

        # Range covers both sessions; history should return completed only.
        today_local = timezone.now().astimezone(tz).date()
        res = self.client.get(
            "/v1/students/me/sessions",
            {
                "from": (today_local - timedelta(days=10)).isoformat(),
                "to": (today_local + timedelta(days=10)).isoformat(),
                "status": "history",
            },
            HTTP_X_TIMEZONE="Asia/Tashkent",
        )
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()

        found_ids = []
        for day in body.get("items", []):
            for it in day.get("sessions", []):
                found_ids.append(it.get("id"))
                self.assertEqual(it.get("status"), "completed")
        self.assertIn(str(s_completed.id), found_ids)

    def test_upcoming_true_filters_out_ended_sessions(self):
        now_utc = timezone.now().astimezone(ZoneInfo("UTC"))
        ended_start = now_utc - timedelta(hours=2)
        ended_end = now_utc - timedelta(hours=1)
        upcoming_start = now_utc + timedelta(hours=2)
        upcoming_end = upcoming_start + timedelta(minutes=60)

        CourseSession.objects.create(
            course=self.course,
            session_number=21,
            start_at=ended_start,
            end_at=ended_end,
            status=CourseSession.Status.SCHEDULED,
            room_uuid="room-uuid-ended",
            title="",
            description="",
        )
        s_upcoming = CourseSession.objects.create(
            course=self.course,
            session_number=22,
            start_at=upcoming_start,
            end_at=upcoming_end,
            status=CourseSession.Status.SCHEDULED,
            room_uuid="room-uuid-upcoming",
            title="",
            description="",
        )

        today_local = timezone.now().astimezone(ZoneInfo("Asia/Tashkent")).date()
        res = self.client.get(
            "/v1/students/me/sessions",
            {"from": (today_local - timedelta(days=1)).isoformat(), "to": (today_local + timedelta(days=2)).isoformat(), "upcoming": "true"},
            HTTP_X_TIMEZONE="Asia/Tashkent",
        )
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()

        found_ids = []
        for day in body.get("items", []):
            for it in day.get("sessions", []):
                found_ids.append(it.get("id"))
                self.assertIn(it.get("status"), ["scheduled", "live"])
        self.assertIn(str(s_upcoming.id), found_ids)
