import pytest
from django.urls import reverse
from django.utils import timezone
from tutors.models import TutorProfile
from django.contrib.auth import get_user_model

from catalog.models import Subject
from courses.models import GroupCourse

User = get_user_model()


@pytest.mark.django_db
def test_public_search_basic(client):
    u = User.objects.create_user(phone="+998901112233", password="x")
    tp = TutorProfile.objects.create(user=u, first_name="Ali", last_name="Karimov", headline="English Tutor", bio="A"*40, status="approved", languages=["en"], kyc_status="verified")
    subj = Subject.objects.create(name="English", slug="english")
    GroupCourse.objects.create(
        tutor=tp,
        course_type=GroupCourse.CourseType.INDIVIDUAL,
        title="English 1:1",
        description="",
        subject=subj,
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=1,
        min_students=1,
        monthly_price_uzs=200_000,
        status=GroupCourse.Status.PUBLISHED,
    )
    resp = client.get("/v1/tutors?limit=10")
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert "items" in data
    ali = next(it for it in data["items"] if it["fullName"].startswith("Ali"))
    assert "hasIndividualOffer" in ali
    assert "hasGroupCourse" in ali
    assert ali["hasIndividualOffer"] is True
    assert ali["hasGroupCourse"] is False


@pytest.mark.django_db
def test_public_search_price_filter(client):
    u1 = User.objects.create_user(phone="+998901000001", password="x")
    u2 = User.objects.create_user(phone="+998901000002", password="x")
    tp1 = TutorProfile.objects.create(user=u1, first_name="Cheap", last_name="One", headline="Cheap", bio="B"*40, status="approved", languages=["en"], kyc_status="verified")
    tp2 = TutorProfile.objects.create(user=u2, first_name="Exp", last_name="Two", headline="Exp", bio="C"*40, status="approved", languages=["en"], kyc_status="verified")
    subj = Subject.objects.create(name="English", slug="english")
    GroupCourse.objects.create(
        tutor=tp1,
        course_type=GroupCourse.CourseType.GROUP,
        title="Cheap course",
        description="",
        subject=subj,
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=100_000,
        status=GroupCourse.Status.PUBLISHED,
    )
    GroupCourse.objects.create(
        tutor=tp2,
        course_type=GroupCourse.CourseType.GROUP,
        title="Expensive course",
        description="",
        subject=subj,
        duration_months=3,
        lessons_per_week=2,
        lesson_duration_minutes=60,
        max_students=10,
        min_students=2,
        monthly_price_uzs=900_000,
        status=GroupCourse.Status.PUBLISHED,
    )
    resp = client.get("/v1/tutors?priceMin=300000&limit=20")
    assert resp.status_code == 200
    names = [it["fullName"] for it in resp.json()["items"]]
    assert any("Exp" in n for n in names)
    assert all("Cheap" not in n for n in names)


@pytest.mark.django_db
def test_public_search_invalid_price_range(client):
    resp = client.get("/v1/tutors?priceMin=50000&priceMax=10000")
    assert resp.status_code == 400
    js = resp.json()
    assert js.get("code") == "VALIDATION_ERROR"
    assert "priceMin" in js.get("fields", {})


@pytest.mark.django_db
def test_public_search_cursor(client):
    # create > limit tutors
    subj = Subject.objects.create(name="English", slug="english")
    for i in range(15):
        u = User.objects.create_user(phone=f"+99890999{i:03d}", password="x")
        tp = TutorProfile.objects.create(user=u, first_name=f"T{i}", last_name="X", headline="H", bio="D"*40, status="approved", languages=["en"], kyc_status="verified")
        GroupCourse.objects.create(
            tutor=tp,
            course_type=GroupCourse.CourseType.GROUP,
            title=f"Course {i}",
            description="",
            subject=subj,
            duration_months=3,
            lessons_per_week=2,
            lesson_duration_minutes=60,
            max_students=10,
            min_students=2,
            monthly_price_uzs=100_000 + i,
            status=GroupCourse.Status.PUBLISHED,
        )
    first = client.get("/v1/tutors?limit=5")
    assert first.status_code == 200
    cur = first.json()["cursor"]["next"]
    if cur:
        nxt = client.get(f"/v1/tutors?cursor={cur}&limit=5")
        assert nxt.status_code == 200
        assert nxt.json()["items"]
