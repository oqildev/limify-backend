from __future__ import annotations
import uuid
from django.db import models
from django.conf import settings


class Review(models.Model):
    RATING_CHOICES = [(i, str(i)) for i in range(1, 6)]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    # Legacy (booking-based) review link. Kept nullable for backward-compatible data.
    booking = models.OneToOneField(
        "booking.Booking",
        on_delete=models.CASCADE,
        related_name="review",
        null=True,
        blank=True,
    )
    # New (course session attendance-based) review link.
    session_participant = models.OneToOneField(
        "courses.SessionParticipant",
        on_delete=models.CASCADE,
        related_name="review",
        null=True,
        blank=True,
    )
    tutor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tutor_reviews")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_reviews")
    rating = models.PositiveSmallIntegerField(choices=RATING_CHOICES)
    teaching_quality = models.PositiveSmallIntegerField(choices=RATING_CHOICES, null=True, blank=True)
    communication_skills = models.PositiveSmallIntegerField(choices=RATING_CHOICES, null=True, blank=True)
    punctuality = models.PositiveSmallIntegerField(choices=RATING_CHOICES, null=True, blank=True)
    lesson_preparation = models.PositiveSmallIntegerField(choices=RATING_CHOICES, null=True, blank=True)
    is_anonymous = models.BooleanField(default=False)
    would_recommend = models.BooleanField(default=True)
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # Optional tutor reply
    reply_text = models.TextField(blank=True)
    reply_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["tutor", "created_at"], name="idx_rev_tutor_created"),
            models.Index(fields=["student", "created_at"], name="idx_rev_student_created"),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Review({self.public_id}, rating={self.rating})"


class ReviewReply(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    review = models.OneToOneField(Review, on_delete=models.CASCADE, related_name="reply")
    tutor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="review_replies")
    reply = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["tutor", "created_at"], name="idx_reply_tutor_created"),
        ]

    def __str__(self) -> str:  # pragma: no cover
        return f"ReviewReply(review={self.review_id}, tutor={self.tutor_id})"


class ReviewHelpful(models.Model):
    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="helpful_votes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="helpful_reviews")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("review", "user")
        indexes = [
            models.Index(fields=["review"], name="idx_helpful_review"),
            models.Index(fields=["user"], name="idx_helpful_user"),
        ]

    def __str__(self) -> str:  # pragma: no cover
        return f"ReviewHelpful(review={self.review_id}, user={self.user_id})"
