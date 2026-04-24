import pytest
from django.contrib.auth import get_user_model

from tutors.models import TutorProfile


User = get_user_model()


@pytest.mark.django_db
def test_login_returns_avatar_url_from_tutor_avatar_asset_id(client, settings):
    settings.ASSETS_CDN_BASE = "https://cdn.test"

    user = User.objects.create_user(phone="+998901000111", password="Secret123!")
    TutorProfile.objects.create(user=user, avatar_asset_id="abc12345", avatar_url="")

    resp = client.post(
        "/v1/auth/login",
        data={"phone": user.phone, "password": "Secret123!"},
        content_type="application/json",
    )
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert data["user"]["avatarUrl"] == "https://cdn.test/assets/abc12345"

