"""
Group Courses Module - Subscription-based group lessons.

Architecture:
    GroupCourse (Product) -> CourseSubscription (Student enrollment) -> CourseSession (Lessons)
    
Payment model: Monthly recurring payments (not per-lesson).
"""
from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.contrib.postgres.fields import ArrayField
from django.db import models, transaction
from django.db.models import Q, Count, Avg
from django.utils import timezone

if TYPE_CHECKING:
    from django.db.models import QuerySet


class GroupCourse(models.Model):
    """
    A course created by a tutor.
    This is the "product" that students subscribe to.
    Supports both individual (1:1) and group courses.
    """

    class CourseType(models.TextChoices):
        INDIVIDUAL = "individual", "Individual (1:1)"
        GROUP = "group", "Group"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        FULL = "full", "Full (max students reached)"
        IN_PROGRESS = "in_progress", "In Progress"
        COMPLETED = "completed", "Completed"
        ARCHIVED = "archived", "Archived"
        CANCELED = "canceled", "Canceled"

    class DurationMonths(models.IntegerChoices):
        THREE = 3, "3 months"
        FOUR = 4, "4 months"
        SIX = 6, "6 months"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tutor = models.ForeignKey(
        "tutors.TutorProfile",
        on_delete=models.CASCADE,
        related_name="group_courses",
    )
    
    # Course type: individual (1:1) or group
    course_type = models.CharField(
        max_length=16,
        choices=CourseType.choices,
        default=CourseType.GROUP,
        help_text="Individual = 1 student max, Group = multiple students",
    )
    
    # Course details
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    subject = models.ForeignKey(
        "catalog.Subject",
        on_delete=models.PROTECT,
        related_name="group_courses",
    )
    
    # Levels (e.g., ["beginner", "intermediate"])
    levels = ArrayField(
        models.CharField(max_length=32),
        default=list,
        blank=True,
        help_text="Target levels for this course",
    )
    
    # Duration and schedule
    duration_months = models.PositiveSmallIntegerField(
        choices=DurationMonths.choices,
        default=DurationMonths.THREE,
    )
    lessons_per_week = models.PositiveSmallIntegerField(
        default=2,
        validators=[MinValueValidator(1), MaxValueValidator(7)],
    )
    lesson_duration_minutes = models.PositiveSmallIntegerField(
        default=60,
        validators=[MinValueValidator(30), MaxValueValidator(180)],
    )
    
    # Capacity
    # For individual courses: max_students=1, min_students=1
    # For group courses: max_students>=2
    max_students = models.PositiveSmallIntegerField(
        default=10,
        validators=[MinValueValidator(1), MaxValueValidator(50)],
        help_text="For individual courses: 1, for group courses: 2-50",
    )
    min_students = models.PositiveSmallIntegerField(
        default=2,
        validators=[MinValueValidator(1), MaxValueValidator(20)],
        help_text="Minimum students required to start the course",
    )
    
    # Pricing (monthly)
    monthly_price_uzs = models.PositiveIntegerField(
        validators=[MinValueValidator(50_000), MaxValueValidator(10_000_000)],
        help_text="Monthly subscription price in UZS (tiyin)",
    )
    
    # Course lifecycle dates
    enrollment_start = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When enrollment opens",
    )
    enrollment_end = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When enrollment closes",
    )
    start_date = models.DateField(
        null=True,
        blank=True,
        help_text="Course start date",
    )
    
    # Status
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    # Listing / enrollment controls
    # NOTE: We keep the existing Status lifecycle (draft/published/in_progress/etc)
    # and use these flags to model "unpublish" and "close enrollment" behavior
    # without introducing new statuses.
    is_listed = models.BooleanField(
        default=True,
        help_text="If false, the course is hidden from public browsing/search.",
    )
    enrollment_closed = models.BooleanField(
        default=False,
        help_text="If true, new subscriptions are blocked even if listed/published.",
    )
    
    # Cover image
    cover_image_url = models.URLField(blank=True)
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["tutor", "status"], name="idx_gc_tutor_status"),
            models.Index(fields=["status", "start_date"], name="idx_gc_status_start"),
            models.Index(fields=["subject", "status"], name="idx_gc_subject_status"),
            models.Index(fields=["course_type", "status"], name="idx_gc_type_status"),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.course_type}) by {self.tutor_id}"

    @property
    def is_individual(self) -> bool:
        """Check if this is an individual (1:1) course."""
        return self.course_type == self.CourseType.INDIVIDUAL

    @property
    def total_price_uzs(self) -> int:
        """Total course price (all months)."""
        return self.monthly_price_uzs * self.duration_months

    @property
    def active_students_count(self) -> int:
        """Count of students with active subscriptions."""
        return self.subscriptions.filter(
            status__in=[
                CourseSubscription.Status.ACTIVE,
                CourseSubscription.Status.TRIAL,
            ]
        ).count()

    @property
    def is_enrollment_open(self) -> bool:
        """Check if enrollment is currently open."""
        # Enrollment is only meaningful for published (pre-start) courses.
        if self.status != self.Status.PUBLISHED:
            return False

        if not self.is_listed:
            return False

        if self.enrollment_closed:
            return False

        now = timezone.now()
        if self.enrollment_start and now < self.enrollment_start:
            return False
        if self.enrollment_end and now > self.enrollment_end:
            return False
        if self.active_students_count >= self.max_students:
            return False
        return True

    @property
    def spots_left(self) -> int:
        """Available spots for new students."""
        return max(0, self.max_students - self.active_students_count)


class CourseSchedule(models.Model):
    """
    Weekly schedule for a course.
    Defines when sessions occur (e.g., Monday 18:00, Wednesday 18:00).
    """
    
    course = models.ForeignKey(
        GroupCourse,
        on_delete=models.CASCADE,
        related_name="schedules",
    )
    weekday = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(6)],
        help_text="0=Monday, 6=Sunday",
    )
    start_time = models.TimeField()
    
    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["course", "weekday", "start_time"],
                name="uniq_course_schedule_slot",
            ),
            models.CheckConstraint(
                check=Q(weekday__gte=0, weekday__lte=6),
                name="ck_schedule_weekday_range",
            ),
        ]
        indexes = [
            models.Index(fields=["course", "weekday"]),
        ]
        ordering = ["weekday", "start_time"]

    def __str__(self) -> str:
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        return f"{days[self.weekday]} {self.start_time.strftime('%H:%M')}"


class CourseSession(models.Model):
    """
    A single lesson session within a course.
    Auto-generated based on CourseSchedule.
    """

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        LIVE = "live", "Live"
        COMPLETED = "completed", "Completed"
        CANCELED = "canceled", "Canceled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    course = models.ForeignKey(
        GroupCourse,
        on_delete=models.CASCADE,
        related_name="sessions",
    )
    
    # Session timing
    session_number = models.PositiveIntegerField(
        help_text="Sequential session number (1, 2, 3...)",
    )
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    
    # Status
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.SCHEDULED,
    )
    
    # Video room
    room_uuid = models.CharField(max_length=128, unique=True)
    
    # Optional session-specific details
    title = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    
    # Recording
    recording_url = models.URLField(blank=True)
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["course", "start_at"], name="idx_cs_course_start"),
            models.Index(fields=["status", "start_at"], name="idx_cs_status_start"),
            models.Index(fields=["room_uuid"], name="idx_cs_room"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["course", "session_number"],
                name="uniq_course_session_number",
            ),
        ]
        ordering = ["start_at"]

    def __str__(self) -> str:
        return f"Session #{self.session_number} of {self.course_id}"

    @property
    def duration_minutes(self) -> int:
        """Session duration in minutes."""
        return int((self.end_at - self.start_at).total_seconds() // 60)

    @property
    def attendance_count(self) -> int:
        """Number of students who attended."""
        return self.participants.filter(
            status=SessionParticipant.Status.ATTENDED
        ).count()


class CourseSubscription(models.Model):
    """
    A student's subscription to a group course.
    Handles monthly billing cycle.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending (awaiting first payment)"
        TRIAL = "trial", "Trial period"
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused (payment issue)"
        CANCELED = "canceled", "Canceled"
        COMPLETED = "completed", "Completed (course finished)"
        EXPIRED = "expired", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    course = models.ForeignKey(
        GroupCourse,
        on_delete=models.CASCADE,
        related_name="subscriptions",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="course_subscriptions",
    )
    
    # Subscription period
    start_date = models.DateField()
    end_date = models.DateField()
    
    # Current billing period
    current_period_start = models.DateField()
    current_period_end = models.DateField()
    
    # Pricing (snapshot at subscription time)
    monthly_price_uzs = models.PositiveIntegerField()
    
    # Status
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    
    # Payment grace period tracking
    grace_period_end = models.DateTimeField(
        null=True,
        blank=True,
        help_text="End of grace period for overdue payment",
    )
    
    # Cancellation
    canceled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(blank=True)
    cancel_at_period_end = models.BooleanField(
        default=False,
        help_text="If True, subscription ends at current period end",
    )
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["student", "status"], name="idx_sub_student_status"),
            models.Index(fields=["course", "status"], name="idx_sub_course_status"),
            models.Index(fields=["current_period_end"], name="idx_sub_period_end"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["course", "student"],
                condition=Q(status__in=["pending", "trial", "active", "paused"]),
                name="uniq_active_subscription_per_student",
            ),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Subscription {self.student_id} -> {self.course_id}"

    @property
    def months_remaining(self) -> int:
        """Number of months remaining in subscription."""
        if self.status in [self.Status.CANCELED, self.Status.EXPIRED]:
            return 0
        today = timezone.now().date()
        if today >= self.end_date:
            return 0
        # Calculate months between today and end_date
        delta = self.end_date - today
        return max(0, delta.days // 30)

    @property
    def total_paid(self) -> int:
        """Total amount paid for this subscription."""
        return self.payments.filter(
            status=SubscriptionPayment.Status.PAID
        ).aggregate(total=models.Sum("amount_uzs"))["total"] or 0

    def can_access_session(self, session: CourseSession) -> bool:
        """Check if student can access a specific session."""
        if self.status not in [self.Status.ACTIVE, self.Status.TRIAL]:
            return False
        if session.course_id != self.course_id:
            return False
        return True


class SessionParticipant(models.Model):
    """
    Tracks student attendance for each session.
    """

    class Status(models.TextChoices):
        REGISTERED = "registered", "Registered"
        ATTENDED = "attended", "Attended"
        ABSENT = "absent", "Absent"
        EXCUSED = "excused", "Excused absence"

    session = models.ForeignKey(
        CourseSession,
        on_delete=models.CASCADE,
        related_name="participants",
    )
    subscription = models.ForeignKey(
        CourseSubscription,
        on_delete=models.CASCADE,
        related_name="session_participations",
    )
    
    # Attendance
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.REGISTERED,
    )
    
    # Timing
    joined_at = models.DateTimeField(null=True, blank=True)
    left_at = models.DateTimeField(null=True, blank=True)
    
    # Duration in session (seconds)
    total_duration_seconds = models.PositiveIntegerField(default=0)
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["session", "status"]),
            models.Index(fields=["subscription", "status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "subscription"],
                name="uniq_session_participant",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.subscription.student_id} in {self.session_id}"

    @property
    def student(self):
        """Shortcut to student user."""
        return self.subscription.student

    def record_join(self) -> None:
        """Record when student joins the session."""
        now = timezone.now()
        # Idempotent: if user is already in an active join (no leave yet), don't reset the timer.
        if self.joined_at and (self.left_at is None or self.left_at < self.joined_at):
            return
        self.joined_at = now
        self.left_at = None
        self.status = self.Status.ATTENDED
        self.save(update_fields=["joined_at", "left_at", "status", "updated_at"])

    def record_leave(self) -> None:
        """Record when student leaves the session."""
        now = timezone.now()
        # Idempotent: if we never joined or already left, don't double count.
        if not self.joined_at or (self.left_at and self.left_at >= self.joined_at):
            self.left_at = now
            self.save(update_fields=["left_at", "updated_at"])
            return

        self.left_at = now
        duration = int((now - self.joined_at).total_seconds())
        self.total_duration_seconds += max(0, duration)
        self.save(update_fields=["left_at", "total_duration_seconds", "updated_at"])


class SubscriptionPayment(models.Model):
    """
    Monthly payment for a course subscription.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"
        CANCELED = "canceled", "Canceled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subscription = models.ForeignKey(
        CourseSubscription,
        on_delete=models.CASCADE,
        related_name="payments",
    )
    
    # Billing period
    billing_month = models.CharField(
        max_length=7,
        help_text="Format: YYYY-MM (e.g., 2025-01)",
    )
    period_start = models.DateField()
    period_end = models.DateField()
    
    # Amount
    amount_uzs = models.PositiveIntegerField()
    
    # Status
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    
    # Payment provider details
    provider = models.CharField(max_length=32, default="payme")
    provider_ref = models.CharField(max_length=128, blank=True)
    provider_data = models.JSONField(default=dict, blank=True)
    
    # Timing
    due_date = models.DateField()
    paid_at = models.DateTimeField(null=True, blank=True)
    
    # Retry tracking
    retry_count = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True)
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["subscription", "billing_month"]),
            models.Index(fields=["status", "due_date"]),
            models.Index(fields=["provider_ref"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["subscription", "billing_month"],
                name="uniq_subscription_billing_month",
            ),
        ]
        ordering = ["-billing_month"]

    def __str__(self) -> str:
        return f"Payment {self.billing_month} for {self.subscription_id}"

    def mark_paid(self, provider_ref: str = "") -> None:
        """Mark payment as paid."""
        self.status = self.Status.PAID
        self.paid_at = timezone.now()
        if provider_ref:
            self.provider_ref = provider_ref
        self.save(update_fields=["status", "paid_at", "provider_ref", "updated_at"])


class GroupClassroom(models.Model):
    """
    Video classroom for group sessions.
    Similar to booking.Classroom but for group courses.
    """

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        LIVE = "live", "Live"
        ENDED = "ended", "Ended"

    session = models.OneToOneField(
        CourseSession,
        on_delete=models.CASCADE,
        related_name="classroom",
    )
    room_uuid = models.CharField(max_length=128, unique=True)
    title = models.CharField(max_length=200, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.SCHEDULED,
    )
    
    # Attendance tracking (JSON format similar to booking.Classroom)
    attendance = models.JSONField(default=dict, blank=True)
    
    # Recording
    recording_url = models.URLField(blank=True)
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["room_uuid"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self) -> str:
        return f"GroupClassroom({self.room_uuid})"
