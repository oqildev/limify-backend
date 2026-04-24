from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient
from datetime import timedelta, date, time

from .models import (
    TutorProfile,
    TutorAvailabilitySettings,
    TutorAvailabilityDay,
    TutorAvailabilityRule,
)


class PublicAvailabilityParityTest(TestCase):
    def setUp(self):
        User = get_user_model()
        # Create a tutor user and profile
        self.tutor = User.objects.create_user(phone="+998901000100")
        self.tp = TutorProfile.objects.create(user=self.tutor, status="approved", timezone="Asia/Tashkent")
        # Ensure availability settings
        TutorAvailabilitySettings.objects.update_or_create(
            tutor=self.tp,
            defaults={
                "min_advance_hours": 0,  # allow immediate for tests
                "max_advance_days": 60,
                "default_lesson_duration": 30,
                "break_between_minutes": 15,
            },
        )
        # Configure a simple template: two windows per active day
        # Pick a future window to avoid clock-related flakes
        # We'll compute the nearest Fri/Sat within 21-28 days from now
        tz_now = timezone.now().date()
        self.date_from = tz_now + timedelta(days=21)
        # Activate all weekdays to keep it simple
        TutorAvailabilityDay.objects.filter(tutor=self.tp).delete()
        TutorAvailabilityRule.objects.filter(tutor=self.tp).delete()
        for wd in range(7):
            TutorAvailabilityDay.objects.create(tutor=self.tp, weekday=wd, active=True)
        # Windows: 10:00-12:00 and 14:00-18:00
        for wd in range(7):
            TutorAvailabilityRule.objects.create(tutor=self.tp, weekday=wd, start_time=time(10, 0), end_time=time(12, 0))
            TutorAvailabilityRule.objects.create(tutor=self.tp, weekday=wd, start_time=time(14, 0), end_time=time(18, 0))

        self.date_to = self.date_from + timedelta(days=2)

        # API client for both me and public endpoints
        self.client = APIClient()
        self.client.force_authenticate(self.tutor)

    def test_public_matches_me_available_slots(self):
        params = {
            "dateFrom": self.date_from.isoformat(),
            "dateTo": self.date_to.isoformat(),
            "slotMinutes": 30,
        }

        # 1) Me preview includes status per slot
        me_resp = self.client.get("/v1/tutors/me/availability/slots", params)
        self.assertEqual(me_resp.status_code, 200, me_resp.content)
        me_data = me_resp.json()
        me_slots_available = [
            {"start": s["start"], "end": s["end"]}
            for s in me_data.get("slots", [])
            if s.get("status") == "available"
        ]
        self.assertTrue(len(me_slots_available) > 0)

        # 2) Public slots should be the same set (filtered to only available, without status)
        pub_resp = self.client.get(f"/v1/tutors/{self.tutor.id}/availability", params)
        self.assertEqual(pub_resp.status_code, 200, pub_resp.content)
        pub_data = pub_resp.json()
        pub_slots = pub_data.get("slots", [])

        # Compare as sets of tuples to be order-agnostic
        me_set = {(s["start"], s["end"]) for s in me_slots_available}
        pub_set = {(s["start"], s["end"]) for s in pub_slots}

        self.assertSetEqual(me_set, pub_set)
