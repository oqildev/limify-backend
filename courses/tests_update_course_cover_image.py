import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from catalog.models import Subject
from core.storage import public_cdn_url_for_key
from tutors.models import TutorProfile

from courses.models import GroupCourse


@pytest.mark.django_db
def test_patch_course_allows_cover_image_key_tmp_prefix():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000321", password="pass12345")
    TutorProfile.objects.create(user=u)
    Subject.objects.create(name="English", slug="english")

    api = APIClient()
    api.force_authenticate(user=u)

    create = api.post(
        "/v1/tutors/me/courses",
        {
            "courseType": "group",
            "title": "IELTS group",
            "description": "Prep",
            "subjectSlug": "english",
            "durationMonths": 3,
            "lessonsPerWeek": 2,
            "lessonDurationMinutes": 60,
            "maxStudents": 10,
            "minStudents": 2,
            "monthlyPriceUzs": 200000,
        },
        format="json",
    )
    assert create.status_code == 201
    course_id = create.json()["id"]

    key = f"course-covers/{u.id}/tmp/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.png"
    resp = api.patch(
        f"/v1/tutors/me/courses/{course_id}",
        {"coverImageKey": key},
        format="json",
    )
    assert resp.status_code == 200
    assert resp.json()["coverImageUrl"] == public_cdn_url_for_key(key)


@pytest.mark.django_db
def test_patch_course_allows_image_key_alias():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000322", password="pass12345")
    TutorProfile.objects.create(user=u)
    Subject.objects.create(name="English", slug="english")

    api = APIClient()
    api.force_authenticate(user=u)

    create = api.post(
        "/v1/tutors/me/courses",
        {
            "courseType": "group",
            "title": "Speaking",
            "description": "Practice",
            "subjectSlug": "english",
            "durationMonths": 3,
            "lessonsPerWeek": 2,
            "lessonDurationMinutes": 60,
            "maxStudents": 10,
            "minStudents": 2,
            "monthlyPriceUzs": 200000,
        },
        format="json",
    )
    assert create.status_code == 201
    course_id = create.json()["id"]

    key = f"course-covers/{u.id}/tmp/cccccccccccccccccccccccccccccccc.jpg"
    resp = api.patch(
        f"/v1/tutors/me/courses/{course_id}",
        {"imageKey": key},
        format="json",
    )
    assert resp.status_code == 200
    assert resp.json()["coverImageUrl"] == public_cdn_url_for_key(key)


@pytest.mark.django_db
def test_patch_course_rejects_cover_image_key_other_user_prefix():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000323", password="pass12345")
    TutorProfile.objects.create(user=u)
    Subject.objects.create(name="English", slug="english")

    api = APIClient()
    api.force_authenticate(user=u)

    create = api.post(
        "/v1/tutors/me/courses",
        {
            "courseType": "group",
            "title": "Grammar",
            "description": "Rules",
            "subjectSlug": "english",
            "durationMonths": 3,
            "lessonsPerWeek": 2,
            "lessonDurationMinutes": 60,
            "maxStudents": 10,
            "minStudents": 2,
            "monthlyPriceUzs": 200000,
        },
        format="json",
    )
    assert create.status_code == 201
    course_id = create.json()["id"]

    bad_key = "course-covers/999999/tmp/not-allowed.png"
    resp = api.patch(
        f"/v1/tutors/me/courses/{course_id}",
        {"coverImageKey": bad_key},
        format="json",
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert "coverImageKey" in body.get("fields", {})


@pytest.mark.django_db
def test_patch_course_allows_cover_update_when_not_draft_and_structural_fields_are_noop():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000324", password="pass12345")
    TutorProfile.objects.create(user=u)
    Subject.objects.create(name="English", slug="english")

    api = APIClient()
    api.force_authenticate(user=u)

    create = api.post(
        "/v1/tutors/me/courses",
        {
            "courseType": "group",
            "title": "IELTS",
            "description": "Prep",
            "subjectSlug": "english",
            "durationMonths": 3,
            "lessonsPerWeek": 1,
            "lessonDurationMinutes": 60,
            "maxStudents": 10,
            "minStudents": 2,
            "monthlyPriceUzs": 200000,
            "schedules": [{"weekday": 2, "startTime": "11:15"}],
        },
        format="json",
    )
    assert create.status_code == 201
    course_id = create.json()["id"]

    GroupCourse.objects.filter(id=course_id).update(status=GroupCourse.Status.PUBLISHED)

    key = f"course-covers/{u.id}/tmp/dddddddddddddddddddddddddddddddd.jpg"
    resp = api.patch(
        f"/v1/tutors/me/courses/{course_id}",
        {
            "coverImageKey": key,
            # Common client behavior: send unchanged structural fields as well
            "durationMonths": 3,
            "lessonsPerWeek": 1,
            "lessonDurationMinutes": 60,
            "startDate": None,
            "schedules": [{"weekday": 2, "startTime": "11:15"}],
        },
        format="json",
    )
    assert resp.status_code == 200
    assert resp.json()["coverImageUrl"] == public_cdn_url_for_key(key)
