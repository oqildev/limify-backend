from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from datetime import time, date


class TutorProfile(models.Model):
    YEARS_CHOICES = [
        ("<1", "<1"),
        ("1-2", "1-2"),
        ("3-5", "3-5"),
        ("6-10", "6-10"),
        ("10+", "10+"),
    ]
    STATUS_CHOICES = [
        ("draft", "draft"),
        ("under_review", "under_review"),
        ("approved", "approved"),
        ("rejected", "rejected"),
    ]
    KYC_CHOICES = [
        ("not_required", "not_required"),
        ("pending", "pending"),
        ("verified", "verified"),
        ("rejected", "rejected"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tutor_profile",
    )
		
    # Basic info
    first_name = models.CharField(max_length=60, blank=True)
    last_name = models.CharField(max_length=60, blank=True)
    email = models.EmailField(blank=True)  # shadow; User.email bilan sync qilamiz
    headline = models.CharField(max_length=120, blank=True)
    bio = models.TextField(blank=True)
    avatar_asset_id = models.CharField(max_length=64, blank=True)
    avatar_url = models.URLField(blank=True)
    timezone = models.CharField(max_length=64, default="Asia/Tashkent")
    # Location (city/country) for public profile
    location_city = models.CharField(max_length=80, blank=True)
    location_country = models.CharField(max_length=80, blank=True)
    experience_years = models.CharField(max_length=5, choices=YEARS_CHOICES, blank=True)
    languages = ArrayField(models.CharField(max_length=8), default=list, blank=True)
    # Optional per-language proficiency map, e.g. {"uz": "native", "en": "advanced"}
    languages_prof = models.JSONField(default=dict, blank=True)
		
    # Qualifications & profile texts
    education_text = models.TextField(blank=True)
    certifications_text = models.TextField(blank=True)
    education = models.TextField(blank=True)
    # Structured education items for public details page
    # Example: [{"degree":"...","orgName":"...","period":{"fromYear":2016,"toYear":2020},"verification":"verified"}]
    education_items = models.JSONField(default=list, blank=True)
    cert_tags = ArrayField(models.CharField(max_length=64), default=list, blank=True)
    experience_details = models.TextField(blank=True)
    recommendations = models.TextField(blank=True)
    has_online_experience = models.BooleanField(default=False)
    level_tags = ArrayField(models.CharField(max_length=32), default=list, blank=True)
    exam_tags = ArrayField(models.CharField(max_length=32), default=list, blank=True)

    # lifecycle
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="draft")
    kyc_status = models.CharField(max_length=16, choices=KYC_CHOICES, default="not_required")
    reject_reason = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # Aggregated/denormalized stats (placeholders until review system implemented)
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=0)  # 0.00 - 5.00
    reviews_count = models.PositiveIntegerField(default=0)
    students_count = models.PositiveIntegerField(default=0)
    lessons_count = models.PositiveIntegerField(default=0)

    class Meta:
        indexes = [
            GinIndex(fields=["languages"]),
            models.Index(fields=["status", "created_at"], name="idx_tp_status_created"),
            models.Index(fields=["rating"], name="idx_tp_rating"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["user"], name="uniq_tutor_user"),
        ]

    # Minimal to'liqlik tekshiruvi (submit oldidan)
    # NOTE: Offers NOT required for onboarding - tutor can add them after approval
    def is_basic_complete(self) -> bool:
        """
        Check if basic profile info is complete for onboarding.
        Offers/courses are NOT required here - they can be added after approval.
        """
        return all([
            bool(self.first_name),
            bool(self.last_name),
            bool(self.headline and len(self.headline) >= 1),
            # For onboarding step progression, accept shorter bio (>=20)
            bool(self.bio and len(self.bio) >= 20),
            bool(self.experience_years),
            bool(self.languages),
            # Offers NOT required for onboarding anymore
        ])

    def is_publishable(self) -> bool:
        """
        Check if tutor profile is ready to be visible in search/catalog.
        Requires at least one published course (individual or group).
        """
        try:
            from courses.models import GroupCourse
            return GroupCourse.objects.filter(
                tutor=self,
                status__in=[
                    GroupCourse.Status.PUBLISHED,
                    GroupCourse.Status.IN_PROGRESS,
                    GroupCourse.Status.FULL,
                ],
            ).exists()
        except Exception:
            return False

    @property
    def is_visible_in_search(self) -> bool:
        """
        Tutor is visible in search if:
        1. Approved status
        2. Has at least one teaching product (offer or course)
        """
        return self.status == "approved" and self.is_publishable()

    def is_qualification_complete(self) -> bool:
        return all([
            bool(self.education and len(self.education) >= 10),
            bool(self.experience_details and len(self.experience_details) >= 20),
        ])


class TutorSubjectOffer(models.Model):
    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="offers")
    subject_id = models.CharField(max_length=64)
    title = models.CharField(max_length=140)
    levels = ArrayField(models.CharField(max_length=20), default=list)
    price_per_hour = models.PositiveIntegerField(validators=[MinValueValidator(10_000), MaxValueValidator(1_000_000)])
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["tutor", "subject_id"])]
        constraints = [
            # Allow multiple offers per subject (IELTS 6.5, IELTS 8, ...).
            # Prevent exact duplicates by making (tutor, subject, title) unique.
            models.UniqueConstraint(fields=["tutor", "subject_id", "title"], name="uniq_offer_tutor_subject_title"),
        ]


class TutorVideoIntro(models.Model):
    STATUS_CHOICES = [("empty", "empty"), ("processing", "processing"), ("ready", "ready"), ("failed", "failed")]
    tutor = models.OneToOneField(TutorProfile, on_delete=models.CASCADE, related_name="video_intro")
    asset_id = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="empty")
    url = models.URLField(blank=True)
    duration_sec = models.PositiveIntegerField(null=True, blank=True)
    thumb_url = models.URLField(blank=True)
    error_code = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class TutorQualification(models.Model):
    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="qual_docs")
    asset_id = models.CharField(max_length=64)
    name = models.CharField(max_length=140)
    file_url = models.URLField(blank=True)
    type = models.CharField(max_length=32, default="certificate")
    size = models.PositiveIntegerField(default=0)
    issuer = models.CharField(max_length=140, blank=True)
    year = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class TutorKycDocument(models.Model):
    class DocType(models.TextChoices):
        DOCUMENT = "document", "Document"

    STATUS_CHOICES = [
        ("pending", "pending"),
        ("verified", "verified"),
        ("rejected", "rejected"),
    ]

    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="kyc_documents")
    doc_id = models.CharField(max_length=64, choices=DocType.choices)
    key = models.TextField()
    filename = models.CharField(max_length=255, blank=True)
    content_type = models.CharField(max_length=120, blank=True)
    size_bytes = models.BigIntegerField(default=0)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["tutor", "key"], name="uniq_tutor_kyc_key"),
        ]
        indexes = [
            models.Index(fields=["tutor", "created_at"], name="idx_kyc_tutor_created"),
            models.Index(fields=["tutor", "status"], name="idx_kyc_tutor_status"),
            models.Index(fields=["tutor", "doc_id"], name="idx_kyc_tutor_docid"),
        ]

class TutorAvailabilityRule(models.Model):
    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="rules")
    weekday = models.PositiveSmallIntegerField()  # 0=Mon ... 6=Sun
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(check=models.Q(weekday__gte=0, weekday__lte=6), name="ck_weekday_range"),
            models.CheckConstraint(check=models.Q(end_time__gt=models.F("start_time")), name="ck_rule_time"),
        ]
        indexes = [models.Index(fields=["tutor", "weekday"])]
class TutorResource(models.Model):
    class ResourceType(models.TextChoices):
        PDF = "pdf", "PDF"
        VIDEO = "video", "Video"
        LINK = "link", "Link"
        OTHER = "other", "Other"

    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="resources")
    title = models.CharField(max_length=140)
    description = models.TextField(blank=True)
    type = models.CharField(max_length=16, choices=ResourceType.choices, default=ResourceType.PDF)
    file_url = models.URLField(blank=True)
    size = models.PositiveIntegerField(default=0)
    is_public = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["tutor", "updated_at"], name="idx_res_tutor_updated"),
        ]


class TutorAvailabilityDay(models.Model):
    """Per-weekday on/off switch. Windows are stored in TutorAvailabilityRule.
    If active=False, UI may keep windows but server will not generate slots.
    """
    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="day_flags")
    weekday = models.PositiveSmallIntegerField()  # 0=Mon ... 6=Sun
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(check=models.Q(weekday__gte=0, weekday__lte=6), name="ck_day_weekday_range"),
            models.UniqueConstraint(fields=["tutor", "weekday"], name="uniq_day_flag_tutor_weekday"),
        ]
        indexes = [models.Index(fields=["tutor", "weekday"])]


class TutorAvailabilitySettings(models.Model):
    tutor = models.OneToOneField(TutorProfile, on_delete=models.CASCADE, related_name="availability_settings")
    min_advance_hours = models.PositiveIntegerField(default=24)
    max_advance_days = models.PositiveIntegerField(default=30)
    default_lesson_duration = models.PositiveIntegerField(default=60)
    break_between_minutes = models.PositiveIntegerField(default=5)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)


class TutorQuickSettings(models.Model):
    tutor = models.OneToOneField(TutorProfile, on_delete=models.CASCADE, related_name="quick_settings")
    enabled = models.BooleanField(default=False)
    auto_approve_regulars = models.BooleanField(default=False)
    min_advance_hours = models.PositiveIntegerField(null=True, blank=True)
    buffer_between_minutes = models.PositiveIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

class TutorAvailabilityException(models.Model):
    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="exceptions")
    date = models.DateField()
    is_open = models.BooleanField(default=False)  # True=override windows, False=blackout/partial close
    start_time = models.TimeField(null=True, blank=True)  # optional: if None and is_open=False -> full-day close
    end_time = models.TimeField(null=True, blank=True)

    class Meta:
        constraints = [
            # If is_open=True -> must provide both start_time and end_time, and end > start
            models.CheckConstraint(
                check=(
                    models.Q(is_open=True, start_time__isnull=False, end_time__isnull=False, end_time__gt=models.F("start_time")) |
                    models.Q(is_open=False)
                ),
                name="ck_exc_open_requires_valid_range",
            ),
            # If is_open=False (closing): allow either full-day close (both NULL) or partial close (both provided with end > start)
            models.CheckConstraint(
                check=(
                    models.Q(is_open=False, start_time__isnull=True, end_time__isnull=True) |
                    models.Q(is_open=False, start_time__isnull=False, end_time__isnull=False, end_time__gt=models.F("start_time")) |
                    models.Q(is_open=True)
                ),
                name="ck_exc_close_range_or_full_day",
            ),
        ]
        indexes = [models.Index(fields=["tutor", "date"])]


class TutorTimeOff(models.Model):
    TYPE_CHOICES = [("vacation", "vacation"), ("break", "break")]
    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="time_off")
    type = models.CharField(max_length=16, choices=TYPE_CHOICES)
    title = models.CharField(max_length=140, blank=True)
    reason = models.TextField(blank=True)
    start_date = models.DateField()
    end_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["tutor", "start_date"], name="idx_tof_tutor_start"),
            models.Index(fields=["tutor", "end_date"], name="idx_tof_tutor_end"),
            models.Index(fields=["tutor", "start_date", "end_date"], name="idx_tof_tutor_start_end"),
        ]
        constraints = [
            models.CheckConstraint(check=models.Q(start_date__lte=models.F("end_date")), name="ck_timeoff_range"),
        ]
