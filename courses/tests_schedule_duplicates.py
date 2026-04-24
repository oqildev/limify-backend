import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from catalog.models import Subject
from tutors.models import TutorProfile


@pytest.mark.django_db
def test_create_course_rejects_duplicate_schedule_slots():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000401", password="pass12345")
    TutorProfile.objects.create(user=u)

    Subject.objects.create(name="English", slug="english")

    api = APIClient()
    api.force_authenticate(user=u)

    resp = api.post(
        "/v1/tutors/me/courses",
        {
            "title": "IELTS group",
            "description": "Prep",
            "subjectSlug": "english",
            "durationMonths": 3,
            "lessonsPerWeek": 2,
            "lessonDurationMinutes": 60,
            "maxStudents": 10,
            "minStudents": 2,
            "monthlyPriceUzs": 200000,
            "schedules": [
                {"weekday": 4, "startTime": "19:45"},
                {"weekday": 4, "startTime": "19:45:00"},
            ],
        },
        format="json",
    )

    assert resp.status_code == 400
    body = resp.json()
    assert body.get("code") == "COURSE_SCHEDULE_DUPLICATE"
