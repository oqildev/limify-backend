from __future__ import annotations

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Subject
from courses.models import CourseSubscription, GroupCourse
from students.models import StudentProfile
from tutors.models import TutorProfile
from messaging.models import GroupParticipant


@pytest.mark.django_db
def test_student_cannot_create_group_conversation_even_with_active_subscription():
    user_model = get_user_model()
    tutor_user = user_model.objects.create_user(phone="+998901110001", password="pass12345")
    student_user = user_model.objects.create_user(phone="+998901110002", password="pass12345")

    tutor_profile = TutorProfile.objects.create(user=tutor_user)
    StudentProfile.objects.create(user=student_user)

    subject = Subject.objects.create(name="Physics", slug="physics")
    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="Physics group",
        subject=subject,
        monthly_price_uzs=200_000,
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

    resp = api.post("/v1/group-conversations", {"courseId": str(course.id)}, format="json")

    assert resp.status_code == 403
    assert resp.json().get("code") == "CONVERSATION_FORBIDDEN"


@pytest.mark.django_db
def test_tutor_can_create_group_conversation_for_own_course():
    user_model = get_user_model()
    tutor_user = user_model.objects.create_user(phone="+998901110003", password="pass12345")
    tutor_profile = TutorProfile.objects.create(user=tutor_user)

    subject = Subject.objects.create(name="Math", slug="math")
    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="Math group",
        subject=subject,
        monthly_price_uzs=250_000,
    )

    api = APIClient()
    api.force_authenticate(user=tutor_user)

    resp = api.post("/v1/group-conversations", {"courseId": str(course.id)}, format="json")

    assert resp.status_code == 201
    body = resp.json()
    assert body["courseId"] == str(course.id)
    assert body["tutorId"] == tutor_user.id


@pytest.mark.django_db
def test_student_can_still_create_direct_conversation():
    user_model = get_user_model()
    tutor_user = user_model.objects.create_user(phone="+998901110004", password="pass12345")
    student_user = user_model.objects.create_user(phone="+998901110005", password="pass12345")

    TutorProfile.objects.create(user=tutor_user)
    StudentProfile.objects.create(user=student_user)

    api = APIClient()
    api.force_authenticate(user=student_user)

    resp = api.post(
        "/v1/conversations/create",
        {"tutorId": tutor_user.id, "studentId": student_user.id},
        format="json",
    )

    assert resp.status_code == 201
    body = resp.json()
    assert body["tutorId"] == tutor_user.id
    assert body["studentId"] == student_user.id


@pytest.mark.django_db
def test_student_can_leave_group_conversation_and_cannot_access_after():
    user_model = get_user_model()
    tutor_user = user_model.objects.create_user(phone="+998901110006", password="pass12345")
    student_user = user_model.objects.create_user(phone="+998901110007", password="pass12345")

    tutor_profile = TutorProfile.objects.create(user=tutor_user)
    StudentProfile.objects.create(user=student_user)

    subject = Subject.objects.create(name="Biology", slug="biology")
    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="Biology group",
        subject=subject,
        monthly_price_uzs=300_000,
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

    tutor_api = APIClient()
    tutor_api.force_authenticate(user=tutor_user)
    create_resp = tutor_api.post("/v1/group-conversations", {"courseId": str(course.id)}, format="json")
    assert create_resp.status_code == 201
    conversation_id = create_resp.json()["id"]

    student_api = APIClient()
    student_api.force_authenticate(user=student_user)

    leave_resp = student_api.post(f"/v1/group-conversations/{conversation_id}/leave", {}, format="json")
    assert leave_resp.status_code == 200
    assert leave_resp.json().get("success") is True

    participant = GroupParticipant.objects.get(conversation_id=conversation_id, user=student_user)
    assert participant.is_active is False

    messages_resp = student_api.get(f"/v1/group-conversations/{conversation_id}/messages")
    assert messages_resp.status_code == 403
    assert messages_resp.json().get("code") == "CONVERSATION_LEFT"

    list_resp = student_api.get("/v1/conversations")
    assert list_resp.status_code == 200
    items = list_resp.json().get("items", [])
    assert not any(item.get("conversationType") == "group" and item.get("conversationId") == conversation_id for item in items)


@pytest.mark.django_db
def test_tutor_cannot_leave_group_conversation():
    user_model = get_user_model()
    tutor_user = user_model.objects.create_user(phone="+998901110008", password="pass12345")
    student_user = user_model.objects.create_user(phone="+998901110009", password="pass12345")

    tutor_profile = TutorProfile.objects.create(user=tutor_user)
    StudentProfile.objects.create(user=student_user)

    subject = Subject.objects.create(name="Chemistry", slug="chemistry")
    course = GroupCourse.objects.create(
        tutor=tutor_profile,
        title="Chemistry group",
        subject=subject,
        monthly_price_uzs=320_000,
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

    tutor_api = APIClient()
    tutor_api.force_authenticate(user=tutor_user)
    create_resp = tutor_api.post("/v1/group-conversations", {"courseId": str(course.id)}, format="json")
    assert create_resp.status_code == 201
    conversation_id = create_resp.json()["id"]

    leave_resp = tutor_api.post(f"/v1/group-conversations/{conversation_id}/leave", {}, format="json")
    assert leave_resp.status_code == 403
    assert leave_resp.json().get("code") == "CONVERSATION_LEAVE_FORBIDDEN"
