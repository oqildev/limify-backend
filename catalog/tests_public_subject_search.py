import pytest

from catalog.models import Subject, SubjectCategory
from tutors.models import TutorProfile
from django.contrib.auth import get_user_model

from courses.models import GroupCourse


User = get_user_model()


@pytest.mark.django_db
def test_subjects_search_returns_card_fields_and_header_stats(client):
    # Subjects
    english = Subject.objects.create(
        name="English",
        slug="english",
        description="Grammar and writing",
        category=SubjectCategory.LANGUAGES,
        icon="globe",
        is_featured=True,
        is_trending=False,
    )
    math = Subject.objects.create(
        name="Algebra",
        slug="algebra",
        description="Equations and functions",
        category=SubjectCategory.MATHEMATICS,
        icon="calculator",
        is_featured=False,
        is_trending=True,
    )

    # Tutors/courses
    u1 = User.objects.create_user(phone="+998901000101", password="x")
    u2 = User.objects.create_user(phone="+998901000102", password="x")
    t1 = TutorProfile.objects.create(user=u1, first_name="A", last_name="One", status="approved", rating=4.90)
    t2 = TutorProfile.objects.create(user=u2, first_name="B", last_name="Two", status="approved", rating=4.70)

    GroupCourse.objects.create(
        tutor=t1,
        course_type=GroupCourse.CourseType.GROUP,
        title="English",
        description="",
        subject=english,
        levels=["elementary", "middle_school"],
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=250_000,
        status=GroupCourse.Status.PUBLISHED,
    )
    GroupCourse.objects.create(
        tutor=t2,
        course_type=GroupCourse.CourseType.GROUP,
        title="English",
        description="",
        subject=english,
        levels=["high_school"],
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=750_000,
        status=GroupCourse.Status.PUBLISHED,
    )
    GroupCourse.objects.create(
        tutor=t2,
        course_type=GroupCourse.CourseType.GROUP,
        title="Algebra",
        description="",
        subject=math,
        levels=["middle_school"],
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=300_000,
        status=GroupCourse.Status.PUBLISHED,
    )

    resp = client.get("/v1/subjects/search?limit=20&sort=popularity")
    assert resp.status_code == 200, resp.content
    data = resp.json()

    assert set(data.keys()) == {"items", "stats", "pagination"}
    assert data["stats"]["subjectsCount"] == 2
    assert data["stats"]["tutorsCount"] == 2
    assert data["stats"]["subjectsCountLabel"] == "2+"
    assert data["stats"]["tutorsCountLabel"] == "2+"

    items = data["items"]
    assert len(items) == 2

    # Popularity sort boosts featured/trending; english is featured so should come first.
    assert items[0]["slug"] == "english"

    english_item = next(it for it in items if it["slug"] == "english")
    assert english_item["tutorsCount"] == 2
    assert english_item["priceRange"]["min"] == 250_000
    assert english_item["priceRange"]["max"] == 750_000
    assert isinstance(english_item["averageRating"], float)
    assert set(english_item["levels"]) >= {"elementary", "middle_school", "high_school"}


@pytest.mark.django_db
def test_subjects_search_rating_min_filters_by_subject_average(client):
    Subject.objects.create(name="English", slug="english", category=SubjectCategory.LANGUAGES)
    english = Subject.objects.get(slug="english")

    u1 = User.objects.create_user(phone="+998901000201", password="x")
    u2 = User.objects.create_user(phone="+998901000202", password="x")
    t1 = TutorProfile.objects.create(user=u1, first_name="A", last_name="One", status="approved", rating=4.00)
    t2 = TutorProfile.objects.create(user=u2, first_name="B", last_name="Two", status="approved", rating=5.00)

    GroupCourse.objects.create(
        tutor=t1,
        course_type=GroupCourse.CourseType.GROUP,
        title="English",
        description="",
        subject=english,
        levels=["A1"],
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.PUBLISHED,
    )
    GroupCourse.objects.create(
        tutor=t2,
        course_type=GroupCourse.CourseType.GROUP,
        title="English",
        description="",
        subject=english,
        levels=["A1"],
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=900_000,
        status=GroupCourse.Status.PUBLISHED,
    )

    # avg is 4.5, so ratingMin 4.6 should filter it out
    resp = client.get("/v1/subjects/search?ratingMin=4.60")
    assert resp.status_code == 200
    assert resp.json()["items"] == []


@pytest.mark.django_db
def test_subjects_search_invalid_query_returns_problem_json(client):
    # invalid: page must be >= 1
    resp = client.get("/v1/subjects/search?page=0")
    assert resp.status_code == 400
    data = resp.json()
    # RFC7807 contract
    assert data["status"] == 400
    assert data["detail"]
    assert data.get("code") == "VALIDATION_ERROR"
    assert "fields" in data


@pytest.mark.django_db
def test_subject_categories_returns_value_label_pairs(client):
    resp = client.get("/v1/subjects/categories")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)
    assert data, "Expected non-empty categories list"
    assert set(data[0].keys()) == {"value", "label"}

    labels = [it["label"] for it in data]
    assert labels == sorted(labels, key=lambda s: (s or "").lower())


@pytest.mark.django_db
def test_subjects_highlights_returns_top_subjects_with_tutors_count(client):
    # Subjects
    Subject.objects.create(name="English", slug="english", category=SubjectCategory.LANGUAGES)
    Subject.objects.create(name="Programming", slug="programming", category=SubjectCategory.COMPUTER_SCIENCE)

    # Tutors/courses
    u1 = User.objects.create_user(phone="+998901000301", password="x")
    u2 = User.objects.create_user(phone="+998901000302", password="x")
    u3 = User.objects.create_user(phone="+998901000303", password="x")
    t1 = TutorProfile.objects.create(user=u1, first_name="A", last_name="One", status="approved", rating=4.9)
    t2 = TutorProfile.objects.create(user=u2, first_name="B", last_name="Two", status="approved", rating=4.7)
    t3 = TutorProfile.objects.create(user=u3, first_name="C", last_name="Three", status="approved", rating=4.6)

    programming = Subject.objects.get(slug="programming")
    english = Subject.objects.get(slug="english")

    # programming has 3 tutors
    GroupCourse.objects.create(tutor=t1, course_type=GroupCourse.CourseType.GROUP, title="Programming", description="", subject=programming, levels=["beginner"], duration_months=3, lessons_per_week=2, lesson_duration_minutes=60, max_students=10, min_students=2, monthly_price_uzs=500_000, status=GroupCourse.Status.PUBLISHED)
    GroupCourse.objects.create(tutor=t2, course_type=GroupCourse.CourseType.GROUP, title="Programming", description="", subject=programming, levels=["intermediate"], duration_months=3, lessons_per_week=2, lesson_duration_minutes=60, max_students=10, min_students=2, monthly_price_uzs=700_000, status=GroupCourse.Status.PUBLISHED)
    GroupCourse.objects.create(tutor=t3, course_type=GroupCourse.CourseType.GROUP, title="Programming", description="", subject=programming, levels=["advanced"], duration_months=3, lessons_per_week=2, lesson_duration_minutes=60, max_students=10, min_students=2, monthly_price_uzs=900_000, status=GroupCourse.Status.PUBLISHED)

    # english has 1 tutor
    GroupCourse.objects.create(tutor=t1, course_type=GroupCourse.CourseType.GROUP, title="English", description="", subject=english, levels=["A1"], duration_months=3, lessons_per_week=2, lesson_duration_minutes=60, max_students=10, min_students=2, monthly_price_uzs=300_000, status=GroupCourse.Status.PUBLISHED)

    resp = client.get("/v1/subjects/highlights?limit=12")
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert set(data.keys()) == {"items"}
    assert data["items"], "Expected non-empty highlights"

    # first should be programming (3 tutors)
    assert data["items"][0]["slug"] == "programming"
    assert data["items"][0]["tutorsCount"] == 3
    # each item includes tutorSearchParams for FE navigation to /tutors search
    assert data["items"][0]["tutorSearchParams"] == {"subject": "programming"}
