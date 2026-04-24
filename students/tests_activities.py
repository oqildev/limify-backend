import pytest
from django.urls import reverse
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()

@pytest.mark.django_db
def test_activities_no_params_ok():
    u = User.objects.create(phone="+998901230001")
    client = APIClient()
    client.force_authenticate(user=u)
    resp = client.get("/v1/students/me/activities")
    assert resp.status_code == 200, resp.data
    assert "items" in resp.data

@pytest.mark.django_db
def test_activities_with_limit():
    u = User.objects.create(phone="+998901230002")
    client = APIClient()
    client.force_authenticate(user=u)
    resp = client.get("/v1/students/me/activities", {"limit": 5})
    assert resp.status_code == 200, resp.data
    assert resp.data.get("limit") == 5
