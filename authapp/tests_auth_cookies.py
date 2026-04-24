import pytest
import json
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken


User = get_user_model()


@pytest.mark.django_db
def test_login_sets_httponly_cookies_and_hides_refresh_by_default(client, settings):
    settings.AUTH_RETURN_REFRESH_IN_BODY = False
    settings.AUTH_RETURN_ACCESS_IN_BODY = True

    user = User.objects.create_user(phone="+998901000999", password="Secret123!")

    resp = client.post(
        "/v1/auth/login",
        data=json.dumps({"phone": user.phone, "password": "Secret123!"}),
        content_type="application/json",
    )
    assert resp.status_code == 200, resp.content

    data = resp.json()
    assert "accessToken" in data
    assert "refreshToken" not in data

    assert settings.AUTH_ACCESS_COOKIE_NAME in resp.cookies
    assert settings.AUTH_REFRESH_COOKIE_NAME in resp.cookies

    access_cookie = resp.cookies[settings.AUTH_ACCESS_COOKIE_NAME]
    refresh_cookie = resp.cookies[settings.AUTH_REFRESH_COOKIE_NAME]

    assert access_cookie["httponly"]
    assert refresh_cookie["httponly"]


@pytest.mark.django_db
def test_refresh_accepts_cookie_refresh_and_rotates(client, settings):
    settings.AUTH_RETURN_REFRESH_IN_BODY = False
    settings.AUTH_RETURN_ACCESS_IN_BODY = True

    user = User.objects.create_user(phone="+998901001000", password="Secret123!")

    login = client.post(
        "/v1/auth/login",
        data=json.dumps({"phone": user.phone, "password": "Secret123!"}),
        content_type="application/json",
    )
    assert login.status_code == 200

    # Carry cookies into refresh call
    client.cookies.load(login.cookies)

    resp = client.post("/v1/auth/token/refresh", data=json.dumps({}), content_type="application/json")
    assert resp.status_code == 200, resp.content

    # With rotation enabled, refresh cookie should be set again
    assert settings.AUTH_REFRESH_COOKIE_NAME in resp.cookies
    assert settings.AUTH_ACCESS_COOKIE_NAME in resp.cookies


@pytest.mark.django_db
def test_logout_clears_cookies(client, settings):
    user = User.objects.create_user(phone="+998901001001", password="Secret123!")

    login = client.post(
        "/v1/auth/login",
        data=json.dumps({"phone": user.phone, "password": "Secret123!"}),
        content_type="application/json",
    )
    assert login.status_code == 200

    client.cookies.load(login.cookies)

    resp = client.post("/v1/auth/token/logout", data=json.dumps({}), content_type="application/json")
    assert resp.status_code == 200

    # delete_cookie sends Set-Cookie with empty value
    assert settings.AUTH_ACCESS_COOKIE_NAME in resp.cookies
    assert settings.AUTH_REFRESH_COOKIE_NAME in resp.cookies

    assert resp.cookies[settings.AUTH_ACCESS_COOKIE_NAME].value == ""
    assert resp.cookies[settings.AUTH_REFRESH_COOKIE_NAME].value == ""


@pytest.mark.django_db
def test_me_works_with_access_cookie(client):
    user = User.objects.create_user(phone="+998901001002", password="Secret123!")

    login = client.post(
        "/v1/auth/login",
        data=json.dumps({"phone": user.phone, "password": "Secret123!"}),
        content_type="application/json",
    )
    assert login.status_code == 200

    client.cookies.load(login.cookies)

    resp = client.get("/v1/auth/me")
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert data["user"]["id"] == user.id


@pytest.mark.django_db
def test_login_and_refresh_tokens_include_user_uuid_claim(client, settings):
    settings.AUTH_RETURN_REFRESH_IN_BODY = True
    settings.AUTH_RETURN_ACCESS_IN_BODY = True

    user = User.objects.create_user(phone="+998901001003", password="Secret123!")

    login = client.post(
        "/v1/auth/login",
        data=json.dumps({"phone": user.phone, "password": "Secret123!"}),
        content_type="application/json",
    )
    assert login.status_code == 200, login.content

    body = login.json()
    access = AccessToken(body["accessToken"])
    refresh = RefreshToken(body["refreshToken"])

    assert access["user_id"] == user.id
    assert refresh["user_id"] == user.id
    assert access["userId"] == str(user.uuid)
    assert refresh["userId"] == str(user.uuid)

    client.cookies.load(login.cookies)
    refreshed = client.post("/v1/auth/token/refresh", data=json.dumps({}), content_type="application/json")
    assert refreshed.status_code == 200, refreshed.content
    refreshed_body = refreshed.json()
    refreshed_access = AccessToken(refreshed_body["accessToken"])
    assert refreshed_access["user_id"] == user.id
    assert refreshed_access["userId"] == str(user.uuid)
