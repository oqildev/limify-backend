import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from catalog.models import Subject
from courses.models import GroupCourse
from tutors.models import TutorProfile


@pytest.mark.django_db
def test_patch_individual_course_allows_max_students_1_and_coerces():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000311", password="pass12345")
    TutorProfile.objects.create(user=u)
    Subject.objects.create(name="English", slug="english")

    api = APIClient()
    api.force_authenticate(user=u)

    create = api.post(
        "/v1/tutors/me/courses",
        {
            "courseType": "individual",
            "title": "IELTS 1:1",
            "description": "Prep",
            "subjectSlug": "english",
            "durationMonths": 3,
            "lessonsPerWeek": 2,
            "lessonDurationMinutes": 60,
            "maxStudents": 1,
            "minStudents": 1,
            "monthlyPriceUzs": 200000,
        },
        format="json",
    )
    assert create.status_code == 201
    course_id = create.json()["id"]

    # Sending maxStudents=1 should not error for individual courses
    resp = api.patch(
        f"/v1/tutors/me/courses/{course_id}",
        {"maxStudents": 1},
        format="json",
    )
    assert resp.status_code == 200
    assert resp.json()["maxStudents"] == 1

    # Even if client sends another number, it should be coerced to 1
    resp2 = api.patch(
        f"/v1/tutors/me/courses/{course_id}",
        {"maxStudents": 10},
        format="json",
    )
    assert resp2.status_code == 200
    assert resp2.json()["maxStudents"] == 1


@pytest.mark.django_db
def test_patch_group_course_rejects_max_students_below_2():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000312", password="pass12345")
    TutorProfile.objects.create(user=u)
    Subject.objects.create(name="Math", slug="math")

    api = APIClient()
    api.force_authenticate(user=u)

    create = api.post(
        "/v1/tutors/me/courses",
        {
            "courseType": "group",
            "title": "Algebra group",
            "description": "Prep",
            "subjectSlug": "math",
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

    resp = api.patch(
        f"/v1/tutors/me/courses/{course_id}",
        {"maxStudents": 1},
        format="json",
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["fields"]["maxStudents"][0] == "Group courses must have at least 2 max students"


@pytest.mark.django_db
def test_patch_course_updates_monthly_price():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000313", password="pass12345")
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

    patch = api.patch(
        f"/v1/tutors/me/courses/{course_id}",
        {"monthlyPriceUzs": "100000"},
        format="json",
    )
    assert patch.status_code == 200
    assert patch.json()["monthlyPriceUzs"] == 100000


@pytest.mark.django_db
def test_patch_course_updates_subject_slug():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000314", password="pass12345")
    TutorProfile.objects.create(user=u)
    Subject.objects.create(name="English", slug="english")
    Subject.objects.create(name="Math", slug="math")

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

    patch = api.patch(
        f"/v1/tutors/me/courses/{course_id}",
        {"subjectSlug": "math"},
        format="json",
    )
    assert patch.status_code == 200
    assert patch.json()["subjectSlug"] == "math"


@pytest.mark.django_db
def test_patch_course_updates_schedule_in_draft():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000315", password="pass12345")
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
            "schedules": [
                {"weekday": 0, "startTime": "10:00"},
                {"weekday": 2, "startTime": "10:00"},
            ],
        },
        format="json",
    )
    assert create.status_code == 201
    course_id = create.json()["id"]

    patch = api.patch(
        f"/v1/tutors/me/courses/{course_id}",
        {
            "lessonsPerWeek": 1,
            "schedules": [{"weekday": 1, "startTime": "11:00"}],
        },
        format="json",
    )
    assert patch.status_code == 200
    body = patch.json()
    assert body["lessonsPerWeek"] == 1
    assert len(body["schedules"]) == 1


@pytest.mark.django_db
def test_patch_course_structure_not_allowed_when_not_draft_returns_fields():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000316", password="pass12345")
    TutorProfile.objects.create(user=u)
    Subject.objects.create(name="Math", slug="math")

    api = APIClient()
    api.force_authenticate(user=u)

    create = api.post(
        "/v1/tutors/me/courses",
        {
            "courseType": "group",
            "title": "Algebra group",
            "description": "Prep",
            "subjectSlug": "math",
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

    # Force non-draft status (publishing is intentionally gated behind /publish endpoint).
    GroupCourse.objects.filter(id=course_id).update(status=GroupCourse.Status.PUBLISHED)

    resp = api.patch(
        f"/v1/tutors/me/courses/{course_id}",
        {"schedules": [{"weekday": 2, "startTime": "12:15"}]},
        format="json",
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == "COURSE_STRUCTURE_DRAFT_ONLY"
    assert "fields" in body
    assert body["fields"]["nonFieldErrors"][0]
