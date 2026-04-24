import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Subject
from courses.models import CourseSession, CourseSubscription, GroupCourse, SessionParticipant
from reviews.models import Review, ReviewReply
from tutors.models import TutorProfile
from users.models import User


@pytest.mark.django_db
def test_tutor_me_reviews_list_filters_and_pagination(client: APIClient):
    tutor = User.objects.create(phone="+998900000101", first_name="Tutor", last_name="One")
    tutor_profile = TutorProfile.objects.create(user=tutor, first_name="Tutor", last_name="One", status="approved")

    student = User.objects.create(phone="+998900000201", first_name="Student", last_name="One")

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
    sub = CourseSubscription.objects.create(
        course=course_math,
        student=student,
        start_date=today,
        end_date=today + timezone.timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timezone.timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.ACTIVE,
    )

    # Two sessions attended -> two reviews for tutor
    s1 = CourseSession.objects.create(
        course=course_math,
        session_number=1,
        start_at=timezone.now() - timezone.timedelta(days=3),
        end_at=timezone.now() - timezone.timedelta(days=3) + timezone.timedelta(minutes=60),
        status=CourseSession.Status.COMPLETED,
        room_uuid="room-tutor-1",
    )
    sp1 = SessionParticipant.objects.create(session=s1, subscription=sub, status=SessionParticipant.Status.ATTENDED)
    r1 = Review.objects.create(session_participant=sp1, tutor=tutor, student=student, rating=5, comment="Great")

    # Put second session under English course, but subscription can remain for math in tests;
    # create a separate subscription to satisfy FK consistency.
    sub2 = CourseSubscription.objects.create(
        course=course_eng,
        student=student,
        start_date=today,
        end_date=today + timezone.timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timezone.timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.ACTIVE,
    )
    s2 = CourseSession.objects.create(
        course=course_eng,
        session_number=1,
        start_at=timezone.now() - timezone.timedelta(days=2),
        end_at=timezone.now() - timezone.timedelta(days=2) + timezone.timedelta(minutes=60),
        status=CourseSession.Status.COMPLETED,
        room_uuid="room-tutor-2",
    )
    sp2 = SessionParticipant.objects.create(session=s2, subscription=sub2, status=SessionParticipant.Status.ATTENDED)
    r2 = Review.objects.create(session_participant=sp2, tutor=tutor, student=student, rating=4, comment="Good")
    ReviewReply.objects.create(review=r2, tutor=tutor, reply="Thanks")

    # Another tutor's review must not leak
    other_tutor = User.objects.create(phone="+998900000301", first_name="Tutor", last_name="Two")
    other_tutor_profile = TutorProfile.objects.create(user=other_tutor, first_name="Tutor", last_name="Two", status="approved")
    subj_phy = Subject.objects.create(name="Physics", slug="physics")
    course_phy = GroupCourse.objects.create(
        tutor=other_tutor_profile,
        title="Physics group",
        description="Prep",
        subject=subj_phy,
        duration_months=GroupCourse.DurationMonths.THREE,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.IN_PROGRESS,
        is_listed=True,
    )
    sub_other = CourseSubscription.objects.create(
        course=course_phy,
        student=student,
        start_date=today,
        end_date=today + timezone.timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timezone.timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.ACTIVE,
    )
    s3 = CourseSession.objects.create(
        course=course_phy,
        session_number=1,
        start_at=timezone.now() - timezone.timedelta(days=1),
        end_at=timezone.now() - timezone.timedelta(days=1) + timezone.timedelta(minutes=60),
        status=CourseSession.Status.COMPLETED,
        room_uuid="room-tutor-3",
    )
    sp3 = SessionParticipant.objects.create(session=s3, subscription=sub_other, status=SessionParticipant.Status.ATTENDED)
    Review.objects.create(session_participant=sp3, tutor=other_tutor, student=student, rating=5, comment="Other")

    client.force_authenticate(user=tutor)

    resp = client.get("/v1/tutors/me/reviews/?page=1&page_size=1")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] == 2
    assert len(data["results"]) == 1
    item0 = data["results"][0]
    assert "studentAvatar" in item0
    assert item0["studentAvatar"] is None
    assert item0["totalLessonsWithTutor"] == 2

    resp2 = client.get("/v1/tutors/me/reviews/?rating=5")
    assert resp2.status_code == 200
    items = resp2.json()["results"]
    assert len(items) == 1
    assert items[0]["rating"] == 5
    assert items[0]["totalLessonsWithTutor"] == 2

    resp3 = client.get("/v1/tutors/me/reviews/?has_reply=true")
    assert resp3.status_code == 200
    items3 = resp3.json()["results"]
    assert len(items3) == 1
    assert items3[0]["id"] == str(r2.public_id)
    assert items3[0]["reply"]["text"] == "Thanks"
    assert items3[0]["totalLessonsWithTutor"] == 2

    resp4 = client.get("/v1/tutors/me/reviews/?has_reply=false")
    assert resp4.status_code == 200
    items4 = resp4.json()["results"]
    assert len(items4) == 1
    assert items4[0]["id"] == str(r1.public_id)


@pytest.mark.django_db
def test_review_reply_flow_and_errors(client: APIClient):
    tutor = User.objects.create(phone="+998900000111", first_name="Tutor", last_name="One")
    tutor_profile = TutorProfile.objects.create(user=tutor, first_name="Tutor", last_name="One", status="approved")

    student = User.objects.create(phone="+998900000211", first_name="Student", last_name="One")

    subj = Subject.objects.create(name="Math", slug="math")
    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="Math group",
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

    s = CourseSession.objects.create(
        course=course,
        session_number=1,
        start_at=timezone.now() - timezone.timedelta(days=1),
        end_at=timezone.now() - timezone.timedelta(days=1) + timezone.timedelta(minutes=60),
        status=CourseSession.Status.COMPLETED,
        room_uuid="room-reply-1",
    )
    sp = SessionParticipant.objects.create(session=s, subscription=sub, status=SessionParticipant.Status.ATTENDED)
    r = Review.objects.create(session_participant=sp, tutor=tutor, student=student, rating=5, comment="Nice")

    client.force_authenticate(user=tutor)
    ok = client.post(f"/v1/reviews/{r.public_id}/reply/", {"reply": "Thank you"}, format="json")
    assert ok.status_code == 200
    assert ok.json()["ok"] is True

    conflict = client.post(f"/v1/reviews/{r.public_id}/reply/", {"reply": "Again"}, format="json")
    assert conflict.status_code == 409
    assert conflict.json().get("code") == "REVIEW_REPLY_ALREADY_EXISTS"

    other = User.objects.create(phone="+998900000311", first_name="Tutor", last_name="Two")
    TutorProfile.objects.create(user=other, first_name="Tutor", last_name="Two", status="approved")
    client.force_authenticate(user=other)
    forbidden = client.post(f"/v1/reviews/{r.public_id}/reply/", {"reply": "Hey"}, format="json")
    assert forbidden.status_code == 403
    assert forbidden.json().get("code") == "REVIEW_REPLY_NOT_ALLOWED"

    missing = client.post("/v1/reviews/00000000-0000-0000-0000-000000000000/reply/", {"reply": "Hey"}, format="json")
    assert missing.status_code == 404
    assert missing.json().get("code") == "REVIEW_NOT_FOUND"


@pytest.mark.django_db
def test_tutor_ratings_summary(client: APIClient):
    tutor = User.objects.create(phone="+998900000121", first_name="Tutor", last_name="One")
    tutor_profile = TutorProfile.objects.create(user=tutor, first_name="Tutor", last_name="One", status="approved")
    student = User.objects.create(phone="+998900000221", first_name="Student", last_name="One")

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
    sub1 = CourseSubscription.objects.create(
        course=course_math,
        student=student,
        start_date=today,
        end_date=today + timezone.timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timezone.timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.ACTIVE,
    )
    sub2 = CourseSubscription.objects.create(
        course=course_eng,
        student=student,
        start_date=today,
        end_date=today + timezone.timedelta(days=90),
        current_period_start=today,
        current_period_end=today + timezone.timedelta(days=30),
        monthly_price_uzs=200_000,
        status=CourseSubscription.Status.ACTIVE,
    )

    now = timezone.now()
    s1 = CourseSession.objects.create(
        course=course_math,
        session_number=1,
        start_at=now - timezone.timedelta(days=10),
        end_at=now - timezone.timedelta(days=10) + timezone.timedelta(minutes=60),
        status=CourseSession.Status.COMPLETED,
        room_uuid="room-sum-1",
    )
    sp1 = SessionParticipant.objects.create(session=s1, subscription=sub1, status=SessionParticipant.Status.ATTENDED)
    Review.objects.create(session_participant=sp1, tutor=tutor, student=student, rating=5, comment="A")

    s2 = CourseSession.objects.create(
        course=course_eng,
        session_number=1,
        start_at=now - timezone.timedelta(days=40),
        end_at=now - timezone.timedelta(days=40) + timezone.timedelta(minutes=60),
        status=CourseSession.Status.COMPLETED,
        room_uuid="room-sum-2",
    )
    sp2 = SessionParticipant.objects.create(session=s2, subscription=sub2, status=SessionParticipant.Status.ATTENDED)
    r_old = Review.objects.create(session_participant=sp2, tutor=tutor, student=student, rating=3, comment="B")
    Review.objects.filter(id=r_old.id).update(created_at=now - timezone.timedelta(days=40))

    client.force_authenticate(user=tutor)
    resp = client.get("/v1/tutors/me/ratings/summary/")
    assert resp.status_code == 200
    data = resp.json()
    assert data["totalReviews"] == 2
    assert set(data["distribution"].keys()) == {"1", "2", "3", "4", "5"}
    assert data["distribution"]["5"] == 1
    assert data["distribution"]["3"] == 1
    assert data["last30DaysAverage"] == 5.0
