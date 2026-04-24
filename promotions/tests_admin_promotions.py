import pytest
from rest_framework.test import APIClient

from users.models import User
from tutors.models import TutorProfile
from promotions.models import PromoCreative, PromoPackage


@pytest.mark.django_db
def test_admin_promotions_requires_admin():
    api = APIClient()
    resp = api.get("/v1/admin/promotions/packages")
    assert resp.status_code in (401, 403)


@pytest.mark.django_db
def test_admin_can_create_package():
    api = APIClient()
    admin = User.objects.create_user(phone="+998902222222", password=None, is_staff=True)
    api.force_authenticate(user=admin)

    resp = api.post(
        "/v1/admin/promotions/packages",
        {
            "key": "bronze",
            "name": "Bronze",
            "placement": "homepage_carousel",
            "durationDays": 7,
            "slots": 1,
            "priceMinorUzs": 50000,
            "currency": "UZS",
            "isActive": True,
        },
        format="json",
    )
    assert resp.status_code == 201
    assert "id" in resp.json()


@pytest.mark.django_db
def test_admin_create_package_duplicate_key_returns_409():
    api = APIClient()
    admin = User.objects.create_user(phone="+998905555555", password=None, is_staff=True)
    api.force_authenticate(user=admin)

    PromoPackage.objects.create(
        key="gold",
        name="Gold",
        placement="homepage_carousel",
        duration_days=30,
        slots=1,
        price_minor_uzs=250_000,
        currency="UZS",
        is_active=True,
    )

    resp = api.post(
        "/v1/admin/promotions/packages",
        {
            "key": "gold",
            "name": "Gold v2",
            "placement": "homepage_carousel",
            "durationDays": 30,
            "slots": 1,
            "priceMinorUzs": 300000,
            "currency": "UZS",
            "isActive": True,
        },
        format="json",
    )

    assert resp.status_code == 409
    body = resp.json()
    assert body.get("code") == "PROMO_PACKAGE_KEY_TAKEN"


@pytest.mark.django_db
def test_admin_can_list_creatives():
    api = APIClient()
    admin = User.objects.create_user(phone="+998903333333", password=None, is_staff=True)
    api.force_authenticate(user=admin)

    tutor_user = User.objects.create_user(phone="+998904444444", password=None)
    tutor = TutorProfile.objects.create(user=tutor_user)

    PromoCreative.objects.create(
        placement=PromoCreative.Placement.HOMEPAGE_CAROUSEL,
        titles={"uz": "Sarlavha", "ru": "Заголовок"},
        subtitles={"uz": "Sub"},
        image_url="https://example.com/img.png",
        tutor=tutor,
        audience_type=PromoCreative.AudienceType.GENERAL,
        subject_slug="math",
        status=PromoCreative.Status.PENDING,
    )

    resp = api.get("/v1/admin/promotions/creatives")
    assert resp.status_code == 200
    body = resp.json()
    assert "items" in body
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["locale"] == "uz"
    assert item["title"] == "Sarlavha"
    assert item["titles"]["ru"] == "Заголовок"

    resp2 = api.get("/v1/admin/promotions/creatives?locale=ru")
    assert resp2.status_code == 200
    item2 = resp2.json()["items"][0]
    assert item2["locale"] == "ru"
    assert item2["title"] == "Заголовок"
