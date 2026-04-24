import pytest
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Subject
from tutors.models import TutorProfile
from courses.models import GroupCourse, CourseSession


@pytest.mark.django_db
def test_tutor_sessions_accepts_datetime_from_to_and_paginates(settings):
    User = get_user_model()
    u = User.objects.create_user(phone="+998901000222", password="Secret123!")
    tp = TutorProfile.objects.create(user=u, timezone="UTC")
    subj = Subject.objects.create(name="English", slug="english")

    course = GroupCourse.objects.create(
        tutor=tp,
        title="Test course",
        description="",
        subject=subj,
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.PUBLISHED,
        is_listed=True,
    )

    base = timezone.datetime(2026, 2, 2, 10, 0, 0, tzinfo=timezone.utc)
    for i in range(3):
        start_at = base + timedelta(hours=i)
        CourseSession.objects.create(
            course=course,
            session_number=i + 1,
            start_at=start_at,
            end_at=start_at + timedelta(minutes=60),
            status=CourseSession.Status.SCHEDULED,
            room_uuid=f"room-uuid-{i}",
            title="",
            description="",
        )

    api = APIClient()
    api.force_authenticate(user=u)

    resp = api.get(
        "/v1/tutors/me/sessions",
        {
            "from": "2026-02-02T00:00:00Z",
            "to": "2026-02-02T23:59:59Z",
            "limit": 2,
            "page": 2,
        },
        HTTP_X_TIMEZONE="UTC",
    )
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert data["total"] == 3
    assert data["limit"] == 2
    assert data["page"] == 2
    assert len(data["items"]) == 1
    assert data["hasMore"] is False

