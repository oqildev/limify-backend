import pytest
from rest_framework.test import APIClient

from users.models import User
from tutors.models import TutorProfile
from promotions.models import PromoPackage


@pytest.mark.django_db
def test_me_promotions_packages_requires_auth():
    api = APIClient()
    resp = api.get("/v1/me/promotions/packages")
    assert resp.status_code in (401, 403)


@pytest.mark.django_db
def test_me_promotions_flow_create_campaign_and_checkout(settings):
    settings.FREEDOMPAY_CHECKOUT_BASE_URL = "https://pay.freedom.example/checkout"

    u = User.objects.create_user(phone="+998901111111", password=None)
    tp = TutorProfile.objects.create(user=u, first_name="A", last_name="B", status="approved")

    pkg = PromoPackage.objects.create(
        key="silver",
        name="Silver",
        placement="homepage_carousel",
        duration_days=30,
        slots=1,
        price_minor_uzs=150_000,
        currency="UZS",
        is_active=True,
    )

    api = APIClient()
    api.force_authenticate(user=u)

    # create creative
    resp = api.post(
        "/v1/me/promotions/creatives",
        {
            "placement": "homepage_carousel",
            "locale": "uz",
            "title": "Test promo",
            "imageUrl": "https://example.com/img.jpg",
            "audienceType": "adult",
            "subjectSlug": "english",
        },
        format="json",
    )
    assert resp.status_code == 201
    creative_id = resp.json()["id"]

    # create campaign
    resp = api.post(
        "/v1/me/promotions/campaigns",
        {"creativeId": creative_id, "packageId": str(pkg.id)},
        format="json",
    )
    assert resp.status_code == 201
    camp_id = resp.json()["id"]

    # list campaigns should include names
    resp = api.get("/v1/me/promotions/campaigns?locale=uz")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) >= 1
    first = items[0]
    assert first["packageName"] == "Silver"
    assert isinstance(first["creativeName"], str)
    assert first["creativeName"]
    assert first["creativeImageUrl"] == "https://example.com/img.jpg"
    assert isinstance(first["creativeTitles"], dict)
    assert first["creativeTitles"].get("uz")

    # checkout
    resp = api.post(f"/v1/me/promotions/campaigns/{camp_id}/checkout", {}, format="json")
    assert resp.status_code == 200
    data = resp.json()
    assert data["redirectUrl"].startswith("https://pay.freedom.example/checkout/")
    assert "paymentId" in data
