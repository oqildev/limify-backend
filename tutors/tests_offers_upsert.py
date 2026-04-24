import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from catalog.models import Subject, SubjectCategory
from tutors.models import TutorProfile
from courses.models import GroupCourse

User = get_user_model()


@pytest.mark.django_db
def test_tutor_courses_post_allows_multiple_courses_same_subject_by_title():
    # Catalog setup
    Subject.objects.create(
        name="IELTS",
        slug="ielts",
        category=SubjectCategory.TEST_PREPARATION,
    )

    # Tutor + existing course
    u = User.objects.create_user(phone="+998901234567", password="x")
    tp = TutorProfile.objects.create(user=u, first_name="Tutor", last_name="One")
    subj = Subject.objects.get(slug="ielts")
    GroupCourse.objects.create(
        tutor=tp,
        course_type=GroupCourse.CourseType.INDIVIDUAL,
        title="IELTS 6.5",
        description="",
        subject=subj,
        levels=["B1"],
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=1,
        min_students=1,
        monthly_price_uzs=300_000,
        status=GroupCourse.Status.DRAFT,
    )

    api = APIClient()
    api.force_authenticate(user=u)

    payload = {
        "courseType": "individual",
        "title": "IELTS 8",
        "description": "",
        "subjectSlug": "ielts",
        "levels": ["B1"],
        "durationMonths": 3,
        "lessonsPerWeek": 2,
        "lessonDurationMinutes": 60,
        "monthlyPriceUzs": 400_000,
    }

    resp = api.post("/v1/tutors/me/courses", payload, format="json")
    assert resp.status_code == 201, resp.content

    # Two courses for same subject with different title
    assert GroupCourse.objects.filter(tutor=tp, subject__slug="ielts").count() == 2
