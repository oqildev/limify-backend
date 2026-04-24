from datetime import timedelta

import pytest
import jwt
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Subject
from tutors.models import TutorProfile
from courses.models import GroupCourse, CourseSession, CourseSubscription


@pytest.mark.django_db
def test_student_can_join_lesson_gets_jitsi_jwt(settings):
    settings.JITSI_DOMAIN = "meet.limify.uz"
    settings.JITSI_JWT_SECRET = "test-secret"
    settings.JITSI_JWT_ISSUER = "limify"
    settings.JITSI_JWT_AUDIENCE = "jitsi"
    settings.JITSI_JWT_BUFFER_HOURS = 2

    User = get_user_model()
    tutor_user = User.objects.create_user(phone="+998900000401", password="pass12345")
    tutor_profile = TutorProfile.objects.create(user=tutor_user)

    student_user = User.objects.create_user(phone="+998900000402", password="pass12345")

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

    now = timezone.now()
    session = CourseSession.objects.create(
        course=course,
        session_number=1,
        start_at=now - timedelta(minutes=5),
        end_at=now + timedelta(minutes=55),
        status=CourseSession.Status.SCHEDULED,
        room_uuid=f"group_{course.id}_1",
        title="Session 1",
    )

    today = now.date()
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

    api = APIClient()
    api.force_authenticate(user=student_user)

    resp = api.post(f"/v1/lessons/{session.id}/join", {}, format="json")
    assert resp.status_code == 200
    data = resp.json()
    assert data["room"] == f"lesson_{session.id}"
    assert isinstance(data["token"], str) and data["token"]

    decoded = jwt.decode(
        data["token"],
        settings.JITSI_JWT_SECRET,
        algorithms=["HS256"],
        audience=settings.JITSI_JWT_AUDIENCE,
        issuer=settings.JITSI_JWT_ISSUER,
    )
    assert decoded["sub"] == settings.JITSI_DOMAIN
    assert decoded["room"] == f"lesson_{session.id}"
    assert decoded["context"]["user"]["moderator"] is False


@pytest.mark.django_db
def test_tutor_gets_moderator_true_in_jitsi_jwt(settings):
    settings.JITSI_DOMAIN = "meet.limify.uz"
    settings.JITSI_JWT_SECRET = "test-secret"
    settings.JITSI_JWT_ISSUER = "limify"
    settings.JITSI_JWT_AUDIENCE = "jitsi"

    User = get_user_model()
    tutor_user = User.objects.create_user(phone="+998900000411", password="pass12345")
    tutor_profile = TutorProfile.objects.create(user=tutor_user)

    Subject.objects.create(name="Math", slug="math")

    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="Algebra group",
        description="Basics",
        subject=Subject.objects.get(slug="math"),
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.PUBLISHED,
    )

    now = timezone.now()
    session = CourseSession.objects.create(
        course=course,
        session_number=1,
        start_at=now - timedelta(minutes=5),
        end_at=now + timedelta(minutes=55),
        status=CourseSession.Status.SCHEDULED,
        room_uuid=f"group_{course.id}_1",
        title="Session 1",
    )

    api = APIClient()
    api.force_authenticate(user=tutor_user)

    resp = api.post(f"/v1/lessons/{session.id}/join", {}, format="json")
    assert resp.status_code == 200
    token = resp.json()["token"]

    decoded = jwt.decode(
        token,
        settings.JITSI_JWT_SECRET,
        algorithms=["HS256"],
        audience=settings.JITSI_JWT_AUDIENCE,
        issuer=settings.JITSI_JWT_ISSUER,
    )
    assert decoded["context"]["user"]["moderator"] is True


@pytest.mark.django_db
def test_other_student_cannot_join(settings):
    settings.JITSI_DOMAIN = "meet.limify.uz"
    settings.JITSI_JWT_SECRET = "test-secret"
    settings.JITSI_JWT_ISSUER = "limify"
    settings.JITSI_JWT_AUDIENCE = "jitsi"

    User = get_user_model()
    tutor_user = User.objects.create_user(phone="+998900000421", password="pass12345")
    tutor_profile = TutorProfile.objects.create(user=tutor_user)

    student_user = User.objects.create_user(phone="+998900000422", password="pass12345")

    Subject.objects.create(name="English", slug="english-2")

    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="IELTS group",
        description="Prep",
        subject=Subject.objects.get(slug="english-2"),
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.PUBLISHED,
    )

    now = timezone.now()
    session = CourseSession.objects.create(
        course=course,
        session_number=1,
        start_at=now - timedelta(minutes=5),
        end_at=now + timedelta(minutes=55),
        status=CourseSession.Status.SCHEDULED,
        room_uuid=f"group_{course.id}_1",
        title="Session 1",
    )

    api = APIClient()
    api.force_authenticate(user=student_user)

    resp = api.post(f"/v1/lessons/{session.id}/join", {}, format="json")
    assert resp.status_code == 403
