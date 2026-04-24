import pytest
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Subject
from tutors.models import TutorProfile
from courses.models import GroupCourse, CourseSubscription


@pytest.mark.django_db
def test_get_my_subscriptions_wraps_active_and_past_under_items():
    User = get_user_model()

    tutor_user = User.objects.create_user(phone="+998900000511", password="pass12345")
    tutor_profile = TutorProfile.objects.create(user=tutor_user)

    student_user = User.objects.create_user(phone="+998900000512", password="pass12345")

    Subject.objects.create(name="English", slug="english")

    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="IELTS group",
        description="Prep",
        subject=Subject.objects.get(slug="english"),
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.PUBLISHED,
    )

    today = timezone.now().date()

    CourseSubscription.objects.create(
        course=course,
        student=student_user,
        start_date=today,
        end_date=today + timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.ACTIVE,
    )

    CourseSubscription.objects.create(
        course=course,
        student=student_user,
        start_date=today - timedelta(days=120),
        end_date=today - timedelta(days=30),
        current_period_start=today - timedelta(days=60),
        current_period_end=today - timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.COMPLETED,
    )

    api = APIClient()
    api.force_authenticate(user=student_user)

    resp = api.get("/v1/subscriptions")
    assert resp.status_code == 200

    data = resp.json()
    assert "items" in data
    assert "active" in data["items"]
    assert "past" in data["items"]

    assert isinstance(data["items"]["active"], list)
    assert isinstance(data["items"]["past"], list)

    # Backwards-incompatible keys should not be top-level anymore
    assert "active" not in data
    assert "past" not in data
