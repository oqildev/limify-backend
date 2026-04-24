import pytest
from datetime import timedelta, time

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Subject
from tutors.models import TutorProfile
from courses.models import GroupCourse, CourseSubscription, CourseSchedule


@pytest.mark.django_db
def test_unpublish_hides_course_from_public_list():
    User = get_user_model()

    tutor_user = User.objects.create_user(phone="+998900000611", password="pass12345")
    tutor_profile = TutorProfile.objects.create(user=tutor_user)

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
        is_listed=True,
    )

    public = APIClient()
    resp = public.get("/v1/courses")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert any(item["id"] == str(course.id) for item in items)

    api = APIClient()
    api.force_authenticate(user=tutor_user)

    resp = api.post(f"/v1/tutors/me/courses/{course.id}/unpublish")
    assert resp.status_code == 200

    resp = public.get("/v1/courses")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert not any(item["id"] == str(course.id) for item in items)


@pytest.mark.django_db
def test_publish_endpoint_accepts_post_and_publishes_course():
    User = get_user_model()

    tutor_user = User.objects.create_user(phone="+998900000612", password="pass12345")
    tutor_profile = TutorProfile.objects.create(user=tutor_user)

    Subject.objects.create(name="English", slug="english")

    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="IELTS draft",
        description="Prep",
        subject=Subject.objects.get(slug="english"),
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        start_date=timezone.now().date() + timedelta(days=1),
        status=GroupCourse.Status.DRAFT,
        is_listed=False,
    )
    CourseSchedule.objects.create(course=course, weekday=0, start_time=time(18, 0))

    api = APIClient()
    api.force_authenticate(user=tutor_user)

    resp = api.post(f"/v1/tutors/me/courses/{course.id}/publish")
    assert resp.status_code == 200
    course.refresh_from_db()
    assert course.status == GroupCourse.Status.PUBLISHED
    assert course.is_listed is True


@pytest.mark.django_db
def test_close_enrollment_blocks_subscribe():
    User = get_user_model()

    tutor_user = User.objects.create_user(phone="+998900000621", password="pass12345")
    tutor_profile = TutorProfile.objects.create(user=tutor_user)

    student_user = User.objects.create_user(phone="+998900000622", password="pass12345")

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
        start_date=timezone.now().date() + timedelta(days=10),
        status=GroupCourse.Status.PUBLISHED,
        is_listed=True,
        enrollment_closed=False,
    )

    api = APIClient()
    api.force_authenticate(user=tutor_user)

    resp = api.post(f"/v1/tutors/me/courses/{course.id}/close-enrollment")
    assert resp.status_code == 200

    student_api = APIClient()
    student_api.force_authenticate(user=student_user)

    resp = student_api.post("/v1/subscriptions/subscribe", {"courseId": str(course.id)}, format="json")
    assert resp.status_code == 400


@pytest.mark.django_db
def test_archive_blocked_when_active_subscriptions_exist():
    User = get_user_model()

    tutor_user = User.objects.create_user(phone="+998900000631", password="pass12345")
    tutor_profile = TutorProfile.objects.create(user=tutor_user)

    student_user = User.objects.create_user(phone="+998900000632", password="pass12345")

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
        is_listed=True,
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

    api = APIClient()
    api.force_authenticate(user=tutor_user)

    resp = api.post(f"/v1/tutors/me/courses/{course.id}/archive")
    assert resp.status_code == 409
