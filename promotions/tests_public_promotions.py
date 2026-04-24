from django.utils import timezone
import pytest

from rest_framework.test import APIClient

from users.models import User
from tutors.models import TutorProfile

from promotions.models import PromoCreative, PromoCampaign


@pytest.mark.django_db
def test_promotions_requires_placement(client: APIClient):
    resp = client.get("/v1/promotions")
    assert resp.status_code == 400
    assert resp.json().get("code") == "VALIDATION_ERROR"


@pytest.mark.django_db
def test_promotions_returns_paid_active_campaigns(client: APIClient):
    u = User.objects.create_user(phone="+998900000001", password=None)
    tp = TutorProfile.objects.create(user=u, first_name="A", last_name="B", status="approved")

    creative = PromoCreative.objects.create(
        placement=PromoCreative.Placement.HOMEPAGE_CAROUSEL,
        locale="uz",
        title="Arabic for Adults",
        subtitle="",
        image_url="https://example.com/img.jpg",
        audience_type=PromoCreative.AudienceType.ADULT,
        subject_slug="arabic",
        tutor=tp,
        status=PromoCreative.Status.ACTIVE,
    )

    now = timezone.now()
    PromoCampaign.objects.create(
        creative=creative,
        owner_tutor=tp,
        starts_at=now - timezone.timedelta(days=1),
        ends_at=now + timezone.timedelta(days=1),
        priority=90,
        status=PromoCampaign.Status.ACTIVE,
        payment_status=PromoCampaign.PaymentStatus.PAID,
    )

    # Unpaid should not appear
    PromoCampaign.objects.create(
        creative=creative,
        owner_tutor=tp,
        starts_at=now - timezone.timedelta(days=1),
        ends_at=now + timezone.timedelta(days=1),
        priority=100,
        status=PromoCampaign.Status.ACTIVE,
        payment_status=PromoCampaign.PaymentStatus.UNPAID,
    )

    resp = client.get("/v1/promotions?placement=homepage_carousel&locale=uz&limit=10")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert len(data["items"]) == 1
    item = data["items"][0]
    assert item["isSponsored"] is True
    assert item["tutorId"] == tp.user_id
    assert item["placement"] == "homepage_carousel"


@pytest.mark.django_db
def test_promotions_limit(client: APIClient):
    u = User.objects.create_user(phone="+998900000002", password=None)
    tp = TutorProfile.objects.create(user=u, first_name="A", last_name="B", status="approved")
    now = timezone.now()

    for i in range(5):
        creative = PromoCreative.objects.create(
            placement=PromoCreative.Placement.HOMEPAGE_CAROUSEL,
            locale="uz",
            title=f"Card {i}",
            subtitle="",
            image_url="https://example.com/img.jpg",
            audience_type=PromoCreative.AudienceType.GENERAL,
            subject_slug="",
            tutor=tp,
            status=PromoCreative.Status.ACTIVE,
        )
        PromoCampaign.objects.create(
            creative=creative,
            owner_tutor=tp,
            starts_at=now - timezone.timedelta(days=1),
            ends_at=now + timezone.timedelta(days=1),
            priority=10 + i,
            status=PromoCampaign.Status.ACTIVE,
            payment_status=PromoCampaign.PaymentStatus.PAID,
        )

    resp = client.get("/v1/promotions?placement=homepage_carousel&locale=uz&limit=2")
    assert resp.status_code == 200
    assert len(resp.json()["items"]) == 2
