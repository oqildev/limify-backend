from __future__ import annotations
from django.db import models
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone


# NOTE: Old booking Payment model removed.
# Subscription payments are now handled in courses.models.SubscriptionPayment


class FeeConfig(models.Model):
    """Configurable platform fees managed by admins.

    For MVP we use a single key: 'platform_fee_percent'. Multiple rows allow history/versioning.
    Exactly one active row per key is expected; helper enforces this behavior when activating.
    """

    KEY_PLATFORM_FEE = "platform_fee_percent"

    id = models.AutoField(primary_key=True)
    key = models.CharField(max_length=64, default=KEY_PLATFORM_FEE, db_index=True)
    percent = models.PositiveSmallIntegerField(help_text="Percent in 0..100")
    is_active = models.BooleanField(default=True, db_index=True)
    valid_from = models.DateTimeField(null=True, blank=True)
    valid_to = models.DateTimeField(null=True, blank=True)

    # Optional provenance
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="fees_created"
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="fees_updated"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["key", "is_active"], name="idx_fee_key_active"),
            models.Index(fields=["key", "created_at"], name="idx_fee_key_created"),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:  # pragma: no cover
        return f"FeeConfig({self.key}={self.percent}%, active={self.is_active})"

    @staticmethod
    def _cache_key(key: str) -> str:
        return f"fees:active:{key}"

    @classmethod
    def activate_exclusive(cls, obj: "FeeConfig") -> None:
        """Ensure only this row is active for the same key."""
        cls.objects.filter(key=obj.key).exclude(id=obj.id).update(is_active=False)
        # Bust cache
        cache.delete(cls._cache_key(obj.key))

    @classmethod
    def get_active_percent(cls, key: str = KEY_PLATFORM_FEE) -> int:
        """Return the active percent from DB or fall back to settings.PLATFORM_FEE_PERCENT.

        Caches the result for 60 seconds to reduce DB load.
        """
        ck = cls._cache_key(key)
        cached = cache.get(ck)
        if isinstance(cached, int):
            return cached
        now = timezone.now()
        row = (
            cls.objects.filter(
                key=key,
                is_active=True,
            )
            .filter(models.Q(valid_from__isnull=True) | models.Q(valid_from__lte=now))
            .filter(models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=now))
            .order_by("-created_at")
            .first()
        )
        if row:
            percent = int(row.percent)
        else:
            # fallback to settings
            try:
                from django.conf import settings as _settings

                percent = int(getattr(_settings, "PLATFORM_FEE_PERCENT", 5))
            except Exception:
                percent = 5
        cache.set(ck, percent, timeout=60)
        return percent
