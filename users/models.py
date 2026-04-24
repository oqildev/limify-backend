# users/models.py
from __future__ import annotations
import uuid
from django.db import models
from django.db.models.functions import Lower
from django.core.exceptions import ValidationError
from django.contrib.auth.models import (
    AbstractBaseUser, PermissionsMixin, BaseUserManager
)
from django.utils import timezone
import phonenumbers


def normalize_e164(phone: str) -> str:
    pn = phonenumbers.parse(phone, None)
    if not phonenumbers.is_valid_number(pn):
        raise ValueError("Invalid phone")
    return phonenumbers.format_number(pn, phonenumbers.PhoneNumberFormat.E164)


def phone_lookup_variants(phone_e164: str) -> list[str]:
    """Return possible stored variants for a phone number.

    Historical data may have stored phones with or without leading '+', or digits-only.
    For lookups we consider all such variants to avoid duplicate logical accounts.
    """
    if not phone_e164:
        return []
    digits = "".join(c for c in phone_e164 if c.isdigit())
    variants = {phone_e164}
    if digits:
        variants.add(digits)
        variants.add(f"+{digits}")
    if phone_e164.startswith("+"):
        variants.add(phone_e164[1:])
    return list(variants)


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, phone: str, password: str | None, **extra_fields):
        if not phone:
            raise ValueError("Phone is required")
        phone = normalize_e164(phone)
        user = self.model(phone=phone, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_user(self, phone: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(phone, password, **extra_fields)

    def create_superuser(self, phone: str, password: str, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(phone, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True, db_index=True)
    phone = models.CharField(max_length=20, unique=True, db_index=True)
    email = models.EmailField(blank=True, null=True)
    first_name = models.CharField(max_length=60, blank=True)
    last_name  = models.CharField(max_length=60, blank=True)

    is_active = models.BooleanField(default=True)
    is_staff  = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS: list[str] = []  # superuser yaratishda qo'shimcha maydon shart emas

    def __str__(self) -> str:
        full = f"{self.first_name} {self.last_name}".strip()
        return full or self.phone

    class Meta:
        constraints = [
            # Enforce case-insensitive uniqueness for non-null emails
            models.UniqueConstraint(
                Lower("email"),
                name="uniq_user_email_ci",
                condition=models.Q(email__isnull=False),
            ),
        ]

    # ----------------- Normalization & guards ----------------- #
    def _normalize_phone(self):
        if not self.phone:
            raise ValidationError({"phone": ["Phone is required"]})
        try:
            self.phone = normalize_e164(self.phone)
        except Exception as exc:  # noqa: BLE001
            raise ValidationError({"phone": ["Invalid phone"]}) from exc

    def _normalize_email(self):  # internal helper
        if not self.email:
            self.email = None
            return
        e = self.email.strip()
        if not e:
            self.email = None
            return
        self.email = e.lower()

    def save(self, *args, **kwargs):  # noqa: D401 - simple override
        """Override save to normalize phone/email before DB write.

        NOTE: Uniqueness (case-insensitive) is enforced at DB level via
        the uniq_user_email_ci constraint. This normalization ensures that
        application level checks (iexact queries) behave consistently and
        prevents multiple casing variants being inserted before migrations
        run. Blank strings are coerced to NULL so the partial unique index
        condition (email IS NOT NULL) works as intended.
        """
        self._normalize_phone()
        self._normalize_email()
        return super().save(*args, **kwargs)


class UserDevice(models.Model):
    """Foydalanuvchi qurilmalari (push token / deviceId)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="devices")
    device_id = models.CharField(max_length=128, db_index=True)
    platform = models.CharField(max_length=32, blank=True)  # ios|android|web
    push_token = models.CharField(max_length=256, blank=True)
    user_agent = models.CharField(max_length=256, blank=True)
    last_seen = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "device_id")
        indexes = [models.Index(fields=["device_id"])]

    def touch(self):
        self.last_seen = timezone.now()
        self.save(update_fields=["last_seen"])

    def __str__(self):  # pragma: no cover
        return f"UserDevice({self.user_id}, {self.device_id})"
