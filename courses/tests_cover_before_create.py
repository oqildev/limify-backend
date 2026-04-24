import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from catalog.models import Subject
from core.storage import public_cdn_url_for_key
from tutors.models import TutorProfile


@pytest.mark.django_db
def test_create_course_with_tmp_cover_key():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000301", password="pass12345")
    TutorProfile.objects.create(user=u)

    Subject.objects.create(name="English", slug="english")

    api = APIClient()
    api.force_authenticate(user=u)

    key = f"course-covers/{u.id}/tmp/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.png"

    create = api.post(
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
            "coverImageKey": key,
        },
        format="json",
    )
    assert create.status_code == 201
    data = create.json()
    assert data["coverImageUrl"] == public_cdn_url_for_key(key)


@pytest.mark.django_db
def test_create_course_rejects_non_tmp_cover_key():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000302", password="pass12345")
    TutorProfile.objects.create(user=u)

    Subject.objects.create(name="English", slug="english")

    api = APIClient()
    api.force_authenticate(user=u)

    bad_key = f"course-covers/{u.id}/999/not-allowed.png"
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
            "coverImageKey": bad_key,
        },
        format="json",
    )
    assert resp.status_code == 400
