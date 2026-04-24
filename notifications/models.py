from __future__ import annotations
import uuid
from django.db import models
from django.conf import settings

class SmsLog(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=32, default="eskiz")
    request_id = models.UUIDField(default=uuid.uuid4, editable=False)
    to_number = models.CharField(max_length=32, db_index=True)
    sender = models.CharField(max_length=32, blank=True, null=True)
    message_masked = models.TextField(help_text="OTP ni to‘liq emas, mask holatda saqlang")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    provider_message_id = models.CharField(max_length=128, blank=True, null=True)
    response_code = models.PositiveIntegerField(blank=True, null=True)
    response_body = models.TextField(blank=True, null=True)
    error_message = models.TextField(blank=True, null=True)

    retries = models.PositiveIntegerField(default=0)
    sent_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["to_number"]),
            models.Index(fields=["created_at"]),
            models.Index(fields=["status"]),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.provider} → {self.to_number} [{self.status}]"

def mask_message(msg: str) -> str:
    # Masalan: "123456 — Limify tasdiqlash kodi..." → "****** — Limify tasdiqlash kodi..."
    # yoki raqamni qoldirar, qolganini * qilamiz (politika sizda).
    out = []
    masked = False
    for ch in msg:
        if ch.isdigit():
            out.append("*")
            masked = True
        else:
            out.append(ch)
    return "".join(out) if masked else msg


class Notification(models.Model):
    class Channel(models.TextChoices):
        IN_APP = "in_app", "In-app"
        SMS = "sms", "SMS"
        EMAIL = "email", "Email"
        PUSH = "push", "Push"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        READ = "read", "Read"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    type = models.CharField(max_length=64, db_index=True)
    title_key = models.CharField(max_length=128, blank=True, default="")
    body_key = models.CharField(max_length=128, blank=True, default="")
    payload = models.JSONField(default=dict, blank=True)
    channel = models.CharField(
        max_length=16,
        choices=Channel.choices,
        default=Channel.IN_APP,
        db_index=True,
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.SENT,
        db_index=True,
    )
    sent_at = models.DateTimeField(blank=True, null=True)
    read_at = models.DateTimeField(blank=True, null=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "read_at", "-created_at"]),
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["type", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"Notification({self.user_id}, {self.type}, {self.channel})"
