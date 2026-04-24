from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Subject
from courses.models import CourseSubscription, GroupCourse
from tutors.models import TutorProfile


@pytest.mark.django_db
def test_subscribe_returns_enrollment_closed_code_when_closed():
    User = get_user_model()

    tutor_user = User.objects.create_user(phone="+998900001001", password="pass12345")
    student_user = User.objects.create_user(phone="+998900001002", password="pass12345")
    tutor_profile = TutorProfile.objects.create(user=tutor_user)

    subject = Subject.objects.create(name="Math", slug="math")
    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="Math group",
        description="Prep",
        subject=subject,
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        start_date=timezone.now().date() + timedelta(days=10),
        status=GroupCourse.Status.PUBLISHED,
        is_listed=True,
        enrollment_closed=True,
    )

    api = APIClient()
    api.force_authenticate(user=student_user)

    resp = api.post("/v1/subscriptions/subscribe", {"courseId": str(course.id)}, format="json")
    assert resp.status_code == 400
    data = resp.json()
    assert data.get("code") == "ENROLLMENT_CLOSED"


@pytest.mark.django_db
def test_subscribe_returns_already_enrolled_code_when_exists():
    User = get_user_model()

    tutor_user = User.objects.create_user(phone="+998900001003", password="pass12345")
    student_user = User.objects.create_user(phone="+998900001004", password="pass12345")
    tutor_profile = TutorProfile.objects.create(user=tutor_user)

    subject = Subject.objects.create(name="Physics", slug="physics")
    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="Physics group",
        description="Prep",
        subject=subject,
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        start_date=timezone.now().date() + timedelta(days=10),
        status=GroupCourse.Status.PUBLISHED,
        is_listed=True,
        enrollment_closed=False,
    )

    today = timezone.now().date()
    CourseSubscription.objects.create(
        course=course,
        student=student_user,
        start_date=today,
        end_date=today + timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timedelta(days=30),
        monthly_price_uzs=course.monthly_price_uzs,
        status=CourseSubscription.Status.ACTIVE,
    )

    api = APIClient()
    api.force_authenticate(user=student_user)

    resp = api.post("/v1/subscriptions/subscribe", {"courseId": str(course.id)}, format="json")
    assert resp.status_code == 400
    data = resp.json()
    assert data.get("code") == "ALREADY_ENROLLED"
