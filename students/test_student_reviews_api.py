import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Subject
from courses.models import CourseSession, CourseSubscription, GroupCourse, SessionParticipant
from reviews.models import Review
from students.models import StudentProfile
from tutors.models import TutorProfile
from users.models import User


@pytest.mark.django_db
def test_student_pending_and_submitted_reviews_flow(client: APIClient):
    student = User.objects.create(phone="+998900010001", first_name="Stu", last_name="Dent")
    StudentProfile.objects.create(user=student, first_name="Stu", last_name="Dent", status="active")

    tutor = User.objects.create(phone="+998900020001", first_name="Tu", last_name="Tor")
    tutor_profile = TutorProfile.objects.create(user=tutor, first_name="Tu", last_name="Tor", status="approved")

    subj = Subject.objects.create(name="IELTS", slug="ielts")
    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="IELTS group",
        description="Prep",
        subject=subj,
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.IN_PROGRESS,
        is_listed=True,
    )

    today = timezone.now().date()
    sub = CourseSubscription.objects.create(
        course=course,
        student=student,
        start_date=today,
        end_date=today + timezone.timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timezone.timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.ACTIVE,
    )

    start_at = timezone.now() - timezone.timedelta(days=2)
    end_at = start_at + timezone.timedelta(minutes=60)
    sess = CourseSession.objects.create(
        course=course,
        session_number=1,
        start_at=start_at,
        end_at=end_at,
        status=CourseSession.Status.COMPLETED,
        room_uuid="room-stu-1",
    )
    sp = SessionParticipant.objects.create(
        session=sess,
        subscription=sub,
        status=SessionParticipant.Status.ATTENDED,
    )

    client.force_authenticate(user=student)

    pending = client.get("/v1/students/me/reviews?pendingOnly=true")
    assert pending.status_code == 200
    pdata = pending.json()
    assert pdata["count"] == 1
    assert pdata["results"][0]["lessonId"] == str(sess.id)

    submit = client.post(
        "/v1/reviews/",
        {"lessonId": str(sess.id), "rating": 5, "comment": "Great lesson!"},
        format="json",
    )
    assert submit.status_code == 200
    assert submit.json()["ok"] is True

    submitted = client.get("/v1/students/me/reviews/")
    assert submitted.status_code == 200
    sdata = submitted.json()
    assert sdata["count"] == 1
    item = sdata["results"][0]
    assert item["subject"] == "IELTS"
    assert item["rating"] == 5
    assert item["reply"] is None

    pending2 = client.get("/v1/students/me/reviews?pendingOnly=true")
    assert pending2.status_code == 200
    assert pending2.json()["count"] == 0

    dup = client.post(
        "/v1/reviews/",
        {"lessonId": str(sess.id), "rating": 5, "comment": "Great lesson!"},
        format="json",
    )
    assert dup.status_code == 409
    assert dup.json().get("code") == "REVIEW_ALREADY_EXISTS"


@pytest.mark.django_db
def test_student_review_submit_validations_and_permissions(client: APIClient):
    student = User.objects.create(phone="+998900010002", first_name="Stu", last_name="Dent")
    StudentProfile.objects.create(user=student, first_name="Stu", last_name="Dent", status="active")

    other_student = User.objects.create(phone="+998900010003", first_name="Other", last_name="Student")
    StudentProfile.objects.create(user=other_student, first_name="Other", last_name="Student", status="active")

    tutor = User.objects.create(phone="+998900020002", first_name="Tu", last_name="Tor")
    tutor_profile = TutorProfile.objects.create(user=tutor, first_name="Tu", last_name="Tor", status="approved")

    subj_math = Subject.objects.create(name="Math", slug="math")
    subj_eng = Subject.objects.create(name="English", slug="english")

    course_math = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="Math group",
        description="Prep",
        subject=subj_math,
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.IN_PROGRESS,
        is_listed=True,
    )
    course_eng = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="English group",
        description="Prep",
        subject=subj_eng,
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.IN_PROGRESS,
        is_listed=True,
    )

    today = timezone.now().date()
    sub_student = CourseSubscription.objects.create(
        course=course_math,
        student=student,
        start_date=today,
        end_date=today + timezone.timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timezone.timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.ACTIVE,
    )
    sub_other = CourseSubscription.objects.create(
        course=course_eng,
        student=other_student,
        start_date=today,
        end_date=today + timezone.timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timezone.timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.ACTIVE,
    )

    # Not completed session (scheduled)
    s_not_completed = CourseSession.objects.create(
        course=course_math,
        session_number=1,
        start_at=timezone.now(),
        end_at=timezone.now() + timezone.timedelta(minutes=60),
        status=CourseSession.Status.SCHEDULED,
        room_uuid="room-stu-not-completed",
    )
    SessionParticipant.objects.create(
        session=s_not_completed,
        subscription=sub_student,
        status=SessionParticipant.Status.ATTENDED,
    )

    # Other student's completed+attended session
    s_other = CourseSession.objects.create(
        course=course_eng,
        session_number=1,
        start_at=timezone.now() - timezone.timedelta(days=1),
        end_at=timezone.now() - timezone.timedelta(days=1) + timezone.timedelta(minutes=60),
        status=CourseSession.Status.COMPLETED,
        room_uuid="room-stu-other",
    )
    SessionParticipant.objects.create(
        session=s_other,
        subscription=sub_other,
        status=SessionParticipant.Status.ATTENDED,
    )

    client.force_authenticate(user=student)

    bad_comment = client.post(
        "/v1/reviews/",
        {"lessonId": str(s_not_completed.id), "rating": 5, "comment": "hey"},
        format="json",
    )
    assert bad_comment.status_code == 400
    assert bad_comment.json().get("code") == "VALIDATION_ERROR"

    not_completed = client.post(
        "/v1/reviews/",
        {"lessonId": str(s_not_completed.id), "rating": 5, "comment": "Valid comment"},
        format="json",
    )
    assert not_completed.status_code == 422
    assert not_completed.json().get("code") == "REVIEW_LESSON_NOT_COMPLETED"

    forbidden = client.post(
        "/v1/reviews/",
        {"lessonId": str(s_other.id), "rating": 5, "comment": "Valid comment"},
        format="json",
    )
    assert forbidden.status_code == 403
    assert forbidden.json().get("code") == "NOT_PARTICIPANT"

    missing = client.post(
        "/v1/reviews/",
        {"lessonId": "00000000-0000-0000-0000-000000000000", "rating": 5, "comment": "Valid comment"},
        format="json",
    )
    assert missing.status_code == 404
    assert missing.json().get("code") == "BOOKING_NOT_FOUND"


@pytest.mark.django_db
def test_student_reviews_list_uses_review_uuid(client: APIClient):
    student = User.objects.create(phone="+998900010004", first_name="Stu", last_name="Dent")
    StudentProfile.objects.create(user=student, first_name="Stu", last_name="Dent", status="active")
    tutor = User.objects.create(phone="+998900020004", first_name="Tu", last_name="Tor")
    tutor_profile = TutorProfile.objects.create(user=tutor, first_name="Tu", last_name="Tor", status="approved")

    subj = Subject.objects.create(name="IELTS", slug="ielts")
    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="IELTS group",
        description="Prep",
        subject=subj,
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.IN_PROGRESS,
        is_listed=True,
    )

    today = timezone.now().date()
    sub = CourseSubscription.objects.create(
        course=course,
        student=student,
        start_date=today,
        end_date=today + timezone.timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timezone.timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.ACTIVE,
    )

    start_at = timezone.now() - timezone.timedelta(days=3)
    end_at = start_at + timezone.timedelta(minutes=60)
    sess = CourseSession.objects.create(
        course=course,
        session_number=1,
        start_at=start_at,
        end_at=end_at,
        status=CourseSession.Status.COMPLETED,
        room_uuid="room-stu-uuid",
    )
    sp = SessionParticipant.objects.create(
        session=sess,
        subscription=sub,
        status=SessionParticipant.Status.ATTENDED,
    )
    r = Review.objects.create(session_participant=sp, tutor=tutor, student=student, rating=5, comment="Nice")

    client.force_authenticate(user=student)
    resp = client.get("/v1/students/me/reviews")
    assert resp.status_code == 200
    data = resp.json()
    assert data["results"][0]["id"] == str(r.public_id)
