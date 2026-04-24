import pytest
from rest_framework.test import APIClient

from users.models import User
from tutors.models import TutorProfile
from students.models import StudentProfile


@pytest.mark.django_db
def test_admin_users_requires_admin():
    api = APIClient()
    resp = api.get("/v1/admin/users")
    assert resp.status_code in (401, 403)


@pytest.mark.django_db
def test_admin_can_list_users_filter_role_and_status():
    api = APIClient()
    admin = User.objects.create_user(phone="+998901111111", password=None, is_staff=True)
    api.force_authenticate(user=admin)

    u_student = User.objects.create_user(phone="+998902222222", password=None)
    StudentProfile.objects.create(user=u_student, first_name="Ali", last_name="Student")

    u_tutor = User.objects.create_user(phone="+998903333333", password=None)
    TutorProfile.objects.create(user=u_tutor, first_name="Vali", last_name="Tutor")

    u_blocked = User.objects.create_user(phone="+998904444444", password=None, is_active=False)
    StudentProfile.objects.create(user=u_blocked, first_name="Blocked", last_name="User")

    resp = api.get("/v1/admin/users?role=student")
    assert resp.status_code == 200
    body = resp.json()
    assert "items" in body
    assert all(item["role"] == "student" for item in body["items"])

    resp2 = api.get("/v1/admin/users?status=blocked")
    assert resp2.status_code == 200
    items2 = resp2.json()["items"]
    assert len(items2) >= 1
    assert all(item["status"] == "blocked" for item in items2)


@pytest.mark.django_db
def test_admin_user_delete_soft_blocks():
    api = APIClient()
    admin = User.objects.create_user(phone="+998905555555", password=None, is_staff=True)
    api.force_authenticate(user=admin)

    u = User.objects.create_user(phone="+998906666666", password=None)
    assert u.is_active is True

    resp = api.delete(f"/v1/admin/users/{u.id}")
    assert resp.status_code == 204

    u.refresh_from_db()
    assert u.is_active is False
