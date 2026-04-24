from __future__ import annotations

import uuid

from django.db import models
from django.utils import timezone


class PromoCreative(models.Model):
    class Placement(models.TextChoices):
        HOMEPAGE_CAROUSEL = "homepage_carousel", "Homepage carousel"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING = "pending", "Pending review"
        ACTIVE = "active", "Active"
        REJECTED = "rejected", "Rejected"
        PAUSED = "paused", "Paused"

    class AudienceType(models.TextChoices):
        ADULT = "adult", "Adult"
        KID = "kid", "Kid"
        EXAM = "exam", "Exam"
        GENERAL = "general", "General"

    SUPPORTED_LOCALES = ("uz", "ru", "en")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    placement = models.CharField(max_length=64, choices=Placement.choices)

    # Multi-language titles: {"uz": "...", "ru": "...", "en": "..."}
    titles = models.JSONField(default=dict, help_text="Titles per locale: {uz, ru, en}")
    subtitles = models.JSONField(default=dict, blank=True, help_text="Subtitles per locale: {uz, ru, en}")
    image_url = models.URLField()

    audience_type = models.CharField(
        max_length=16,
        choices=AudienceType.choices,
        default=AudienceType.GENERAL,
    )
    subject_slug = models.SlugField(max_length=140, blank=True)

    tutor = models.ForeignKey(
        "tutors.TutorProfile",
        on_delete=models.CASCADE,
        related_name="promo_creatives",
        help_text="Click target (tutor detail)",
    )

    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["placement", "status"], name="idx_promo_creative_ps"),
            models.Index(fields=["tutor", "status"], name="idx_promo_creative_tutor"),
        ]
        ordering = ["-created_at"]

    def get_title(self, locale: str = "uz") -> str:
        """Get title for locale with fallback to uz."""
        return self.titles.get(locale) or self.titles.get("uz") or ""

    def get_subtitle(self, locale: str = "uz") -> str:
        """Get subtitle for locale with fallback to uz."""
        if not self.subtitles:
            return ""
        return self.subtitles.get(locale) or self.subtitles.get("uz") or ""

    def __str__(self) -> str:
        return f"{self.placement}:{self.get_title()}"


class PromoPackage(models.Model):
    """Admin-managed pricing plans for sponsored placements."""

    class Placement(models.TextChoices):
        HOMEPAGE_CAROUSEL = "homepage_carousel", "Homepage carousel"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    key = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=120)
    placement = models.CharField(max_length=64, choices=Placement.choices)

    duration_days = models.PositiveSmallIntegerField(default=30)
    slots = models.PositiveSmallIntegerField(default=1, help_text="How many concurrent cards this package allows")

    price_minor_uzs = models.PositiveIntegerField()
    currency = models.CharField(max_length=8, default="UZS")

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["placement", "is_active"], name="idx_promo_pkg_place_active"),
        ]
        ordering = ["placement", "price_minor_uzs"]

    def __str__(self) -> str:
        return f"{self.key} ({self.price_minor_uzs} {self.currency})"


class PromoCampaign(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        ENDED = "ended", "Ended"

    class PaymentStatus(models.TextChoices):
        UNPAID = "unpaid", "Unpaid"
        PAID = "paid", "Paid"
        REFUNDED = "refunded", "Refunded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    creative = models.ForeignKey(
        PromoCreative,
        on_delete=models.CASCADE,
        related_name="campaigns",
    )
    package = models.ForeignKey(
        PromoPackage,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="campaigns",
    )
    owner_tutor = models.ForeignKey(
        "tutors.TutorProfile",
        on_delete=models.CASCADE,
        related_name="promo_campaigns",
        help_text="Who paid for this promotion",
    )

    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()

    priority = models.PositiveSmallIntegerField(default=50, help_text="1-100")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    payment_status = models.CharField(
        max_length=16,
        choices=PaymentStatus.choices,
        default=PaymentStatus.UNPAID,
    )

    amount_minor_uzs = models.PositiveIntegerField(default=0)
    currency = models.CharField(max_length=8, default="UZS")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "payment_status"], name="idx_promo_campaign_state"),
            models.Index(fields=["starts_at", "ends_at"], name="idx_promo_campaign_window"),
            models.Index(fields=["priority", "starts_at"], name="idx_promo_campaign_priority"),
        ]
        ordering = ["-priority", "-starts_at"]

    def __str__(self) -> str:
        return f"{self.creative_id} ({self.status}/{self.payment_status})"

    def is_active_now(self) -> bool:
        now = timezone.now()
        return (
            self.status == self.Status.ACTIVE
            and self.payment_status == self.PaymentStatus.PAID
            and self.starts_at <= now < self.ends_at
            and self.creative.status == PromoCreative.Status.ACTIVE
        )


class PromoPayment(models.Model):
    """Payments for promo campaigns (FreedomPay)."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        INTENT_CREATED = "intent_created", "Intent created"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(PromoCampaign, on_delete=models.CASCADE, related_name="payments")
    tutor = models.ForeignKey("tutors.TutorProfile", on_delete=models.CASCADE, related_name="promo_payments")

    amount_minor_uzs = models.PositiveIntegerField()
    currency = models.CharField(max_length=8, default="UZS")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    provider = models.CharField(max_length=20, default="freedompay")
    provider_ref = models.CharField(max_length=128, null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["tutor", "created_at"], name="idx_promo_pay_tutor_created"),
            models.Index(fields=["status", "created_at"], name="idx_promo_pay_status_created"),
        ]
        ordering = ["-created_at"]
