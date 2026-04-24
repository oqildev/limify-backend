import base64
import json
from django.urls import reverse
from django.conf import settings
from django.utils import timezone
from rest_framework.test import APIClient
import pytest

from tutors.models import TutorProfile
from catalog.models import Subject
from courses.models import CourseSession, CourseSubscription, GroupCourse, SessionParticipant
from reviews.models import Review
from users.models import User


@pytest.mark.django_db
def test_public_detail_uses_monthly_courses_and_subject_switch(client: APIClient):
    tutor_user = User.objects.create(id=111, phone="+998901110111")
    tp = TutorProfile.objects.create(user=tutor_user, first_name="A", last_name="B", status="approved")
    subj_math = Subject.objects.create(name="Math", slug="math")
    subj_ph = Subject.objects.create(name="Physics", slug="physics")

    GroupCourse.objects.create(
        tutor=tp,
        course_type=GroupCourse.CourseType.GROUP,
        title="Math course",
        description="",
        subject=subj_math,
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.PUBLISHED,
    )
    GroupCourse.objects.create(
        tutor=tp,
        course_type=GroupCourse.CourseType.GROUP,
        title="Physics course",
        description="",
        subject=subj_ph,
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=300_000,
        status=GroupCourse.Status.PUBLISHED,
    )

    resp = client.get(f"/v1/tutors/{tp.user_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert "pricing" not in data
    assert "packages" not in data
    assert data.get("defaultSelectedSubject") in {"math", "physics"}
    assert any("monthlyPriceUzs" in s for s in data.get("subjects", []))

    # subject switch
    resp2 = client.get(f"/v1/tutors/{tp.user_id}?subject=physics")
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2.get("defaultSelectedSubject") == "physics"


@pytest.mark.django_db
def test_invalid_subject_returns_400(client: APIClient):
    tutor_user = User.objects.create(id=222, phone="+998902220222")
    tp = TutorProfile.objects.create(user=tutor_user, first_name="C", last_name="D", status="approved")
    subject = Subject.objects.create(name="English", slug="english")
    GroupCourse.objects.create(
        tutor=tp,
        course_type=GroupCourse.CourseType.GROUP,
        title="English course",
        description="",
        subject=subject,
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=150_000,
        status=GroupCourse.Status.PUBLISHED,
    )
    resp = client.get(f"/v1/tutors/{tp.user_id}?subject=unknown")
    assert resp.status_code == 400
    data = resp.json()
    assert data.get("code") == "INVALID_SUBJECT"


@pytest.mark.django_db
def test_reviews_summary_shape(client: APIClient):
    tutor_user = User.objects.create(id=333, phone="+998903330333")
    tp = TutorProfile.objects.create(user=tutor_user, first_name="E", last_name="F", status="approved")
    resp = client.get(f"/v1/tutors/{tp.user_id}/reviews/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert set(data["counts"].keys()) == set(["1","2","3","4","5"])
    assert isinstance(data["avg"], float)


@pytest.mark.django_db
def test_reviews_list_cursor_and_subject(client: APIClient):
    tutor_user = User.objects.create(id=444, phone="+998904440444")
    tp = TutorProfile.objects.create(user=tutor_user, first_name="G", last_name="H", status="approved")
    student_user = User.objects.create(id=999, phone="+998909990999")
    # Seed a course session attendance and a review
    subj_math = Subject.objects.create(name="Math", slug="math")
    course = GroupCourse.objects.create(
        tutor=tp,
        course_type=GroupCourse.CourseType.GROUP,
        title="Math course",
        description="",
        subject=subj_math,
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.PUBLISHED,
    )
    today = timezone.now().date()
    sub = CourseSubscription.objects.create(
        course=course,
        student=student_user,
        start_date=today,
        end_date=today + timezone.timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timezone.timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.ACTIVE,
    )
    sess = CourseSession.objects.create(
        course=course,
        session_number=1,
        start_at=timezone.now(),
        end_at=timezone.now() + timezone.timedelta(minutes=60),
        status=CourseSession.Status.COMPLETED,
        room_uuid="room-public-1",
    )
    sp = SessionParticipant.objects.create(
        session=sess,
        subscription=sub,
        status=SessionParticipant.Status.ATTENDED,
    )
    Review.objects.create(session_participant=sp, tutor=tutor_user, student=student_user, rating=5, comment="good")
    resp = client.get(f"/v1/tutors/{tp.user_id}/reviews?limit=1")
    assert resp.status_code == 200
    data = resp.json()
    assert data["items"][0]["subject"] == "math" or data["items"][0]["subject"] == "Math"
    # cursor is optional; when present, smoke check encoder shape
    if "cursor" in data:
        _ = data["cursor"].get("next")


@pytest.mark.django_db
def test_resources_listing(client: APIClient):
    tutor_user = User.objects.create(id=555, phone="+998905550555")
    tp = TutorProfile.objects.create(user=tutor_user, first_name="I", last_name="J", status="approved")
    # without items returns empty list
    resp = client.get(f"/v1/tutors/{tp.user_id}/resources")
    assert resp.status_code == 200
    assert resp.json()["items"] == []


@pytest.mark.django_db
def test_public_detail_includes_group_courses_preview(client: APIClient):
    tutor_user = User.objects.create(id=666, phone="+998906660666")
    tp = TutorProfile.objects.create(user=tutor_user, first_name="T", last_name="utor", status="approved")
    subject = Subject.objects.create(name="Math")
    for i in range(5):
        GroupCourse.objects.create(
            tutor=tp,
            title=f"Course {i}",
            description="",
            subject=subject,
            duration_months=3,
            lessons_per_week=2,
            lesson_duration_minutes=60,
            max_students=10,
            min_students=2,
            monthly_price_uzs=100_000,
            status=GroupCourse.Status.PUBLISHED,
        )

    resp = client.get(f"/v1/tutors/{tp.user_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert "groupCourses" in data
    assert data["groupCourses"]["total"] == 5
    assert data["groupCourses"]["limit"] == 5
    assert len(data["groupCourses"]["items"]) == 5

    resp2 = client.get(f"/v1/tutors/{tp.user_id}?groupCoursesLimit=2")
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["groupCourses"]["total"] == 5
    assert data2["groupCourses"]["limit"] == 2
    assert len(data2["groupCourses"]["items"]) == 2
