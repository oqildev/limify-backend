from __future__ import annotations
import uuid
from django.db import models
from django.conf import settings


class Booking(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested"
        PENDING_PAYMENT = "pending_payment"
        CONFIRMED = "confirmed"
        IN_PROGRESS = "in_progress"
        COMPLETED = "completed"
        CANCELED = "canceled"
        REFUNDED = "refunded"

    class LessonType(models.TextChoices):
        TRIAL = "trial"
        STANDARD = "standard"

    class CancelReason(models.TextChoices):
        TUTOR_REJECTED = "tutor_rejected"
        STUDENT_CANCELED = "student_canceled"
        SYSTEM_TIMEOUT = "system_timeout"
        NO_SHOW_STUDENT = "no_show_student"
        NO_SHOW_TUTOR = "no_show_tutor"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_bookings")
    tutor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tutor_bookings")
    subject_name = models.CharField(max_length=100)
    subject_slug = models.SlugField(max_length=64, null=True, blank=True)
    offer_id = models.IntegerField(null=True, blank=True)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    duration_min = models.PositiveIntegerField()
    price_minor_uzs = models.PositiveIntegerField()
    currency = models.CharField(max_length=8, default="UZS")
    lesson_type = models.CharField(max_length=16, choices=LessonType.choices, default=LessonType.STANDARD)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED)
    cancel_reason = models.CharField(max_length=32, choices=CancelReason.choices, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["student", "start_at"], name="idx_bkg_student_start"),
            models.Index(fields=["tutor", "start_at"], name="idx_bkg_tutor_start"),
            models.Index(fields=["status", "start_at"], name="idx_bkg_status_start"),
            models.Index(fields=["tutor", "start_at", "end_at"], name="idx_bkg_tutor_start_end"),
        ]

    # Managers-like helpers
    @classmethod
    def upcoming_for_student(cls, user_id: int, horizon_days: int = 7, limit: int = 5):
        from django.utils import timezone
        from django.db.models import Q
        now = timezone.now()
        return (
            cls.objects.filter(
                student_id=user_id,
                status__in=[cls.Status.CONFIRMED, cls.Status.PENDING_PAYMENT],
                start_at__gte=now,
                start_at__lte=now + timezone.timedelta(days=horizon_days),
            )
            .select_related("tutor")
            .order_by("start_at")[:limit]
        )

    @classmethod
    def next_for_student(cls, user_id: int):
        from django.utils import timezone
        now = timezone.now()
        return (
            cls.objects.filter(
                student_id=user_id,
                status__in=[cls.Status.CONFIRMED, cls.Status.IN_PROGRESS],
                start_at__gte=now,
            )
            .select_related("tutor")
            .order_by("start_at")
            .first()
        )

    @classmethod
    def today_for_tutor(cls, user_id: int, tz: str, limit: int = 8):
        from django.utils import timezone
        from zoneinfo import ZoneInfo
        try:
            tzinfo = ZoneInfo(tz)
        except Exception:
            tzinfo = ZoneInfo("UTC")
        now_local = timezone.now().astimezone(tzinfo)
        start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timezone.timedelta(days=1)
        # Convert to UTC for filtering
        utc = ZoneInfo("UTC")
        start_utc = start.astimezone(utc)
        end_utc = end.astimezone(utc)
        return (
            cls.objects.filter(
                tutor_id=user_id,
                status__in=[cls.Status.CONFIRMED, cls.Status.IN_PROGRESS, cls.Status.CANCELED],
                start_at__gte=start_utc,
                start_at__lt=end_utc,
            )
            .select_related("student")
            .order_by("start_at")[:limit]
        )


class Classroom(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled"
        LIVE = "live"
        ENDED = "ended"

    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name="classroom")
    room_uuid = models.CharField(max_length=128, unique=True)
    title = models.CharField(max_length=200, blank=True)
    region = models.CharField(max_length=16, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SCHEDULED)
    recording_url = models.URLField(blank=True)
    attendance = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["room_uuid"], name="idx_classroom_room"),
        ]

    def __str__(self) -> str:
        return f"Classroom({self.room_uuid}) for booking {self.booking_id}"


class BookingMaterial(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="materials")
    uploader = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="uploaded_booking_materials")
    label = models.CharField(max_length=200, blank=True)
    key = models.CharField(max_length=512)
    content_type = models.CharField(max_length=128, blank=True)
    size_bytes = models.BigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["booking", "created_at"], name="idx_bkm_booking_created"),
        ]
        ordering = ["created_at"]
