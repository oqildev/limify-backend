# authapp/models.py
from django.db import models
from django.utils import timezone
from django.contrib.postgres.fields import ArrayField
from django.contrib.auth.hashers import make_password, check_password
from datetime import timedelta


class SignupSession(models.Model):
    ROLE_CHOICES = [("student", "student"), ("tutor", "tutor")]

    # identifikatsiya
    role = models.CharField(max_length=16, choices=ROLE_CHOICES)
    phone = models.CharField(max_length=20, db_index=True)
    email = models.EmailField(null=True, blank=True)

    # step1+2 ma'lumotlar (JSON) - UI payloadni vaqtincha saqlash
    payload = models.JSONField(default=dict)

    # OTP
    otp_hash = models.CharField(max_length=256, blank=True)
    otp_expires_at = models.DateTimeField(null=True, blank=True)
    resend_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)

    # hayot sikli
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def otp_expired(self) -> bool:
        return not self.otp_expires_at or timezone.now() > self.otp_expires_at

    def set_otp(self, code: str, ttl_sec: int):
        self.otp_hash = make_password(code)
        self.otp_expires_at = timezone.now() + timedelta(seconds=ttl_sec)
        self.resend_at = timezone.now() + timedelta(seconds=60)

    def check_otp(self, code: str) -> bool:
        return check_password(code, self.otp_hash or "")


class OtpSendLog(models.Model):
    """OTP yuborish tracking (audit & rate limit uchun aniqroq hisob).

    Kodning o'zi saqlanmaydi; hash yoki suffiks saqlash mumkin. Hozir hash yo'q,
    faqat uzunlik va oxirgi 2 raqam (debug uchun) saqlanadi.
    """
    session = models.ForeignKey(
        SignupSession, null=True, blank=True, on_delete=models.SET_NULL, related_name="otp_logs"
    )
    phone = models.CharField(max_length=20, db_index=True)
    provider = models.CharField(max_length=32, default="console")
    is_resend = models.BooleanField(default=False)
    code_len = models.PositiveSmallIntegerField()
    code_suffix = models.CharField(max_length=2)
    meta = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["phone", "created_at"])]
        ordering = ["-created_at"]

    def __str__(self):  # pragma: no cover
        return f"OtpSendLog({self.phone}, resend={self.is_resend}, at={self.created_at:%H:%M:%S})"


class AuditLog(models.Model):
    """Oddiy audit log (signup, login, device events, security)."""
    user = models.ForeignKey('users.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='audit_logs')
    action = models.CharField(max_length=64, db_index=True)
    entity = models.CharField(max_length=64, blank=True)
    entity_id = models.CharField(max_length=64, blank=True)
    meta = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=['action', 'created_at']),
            models.Index(fields=['entity', 'entity_id']),
        ]
        ordering = ['-created_at']

    def __str__(self):  # pragma: no cover
        return f"AuditLog(action={self.action}, user={self.user_id}, entity={self.entity}:{self.entity_id})"

    @staticmethod
    def write(action: str, *, user=None, entity: str = "", entity_id: str = "", meta: dict | None = None):
        try:
            AuditLog.objects.create(
                user=user,
                action=action,
                entity=entity or "",
                entity_id=entity_id or "",
                meta=meta or {},
            )
        except Exception:  # pragma: no cover - audit failures should not break flow
            pass
