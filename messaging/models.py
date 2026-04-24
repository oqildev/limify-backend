from __future__ import annotations
import uuid
from django.db import models
from django.conf import settings
from django.utils import timezone

from courses.models import GroupCourse


class Conversation(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True, db_index=True)
    tutor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations_as_tutor")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations_as_student")
    last_message_at = models.DateTimeField(null=True, blank=True)
    last_message_body = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["tutor", "student"], name="uniq_conversation_pair"),
        ]
        indexes = [
            models.Index(fields=["tutor", "student"], name="idx_conv_pair"),
            models.Index(fields=["last_message_at"], name="idx_conv_last_msg"),
        ]

    def __str__(self) -> str:
        return f"Conv({self.tutor_id}->{self.student_id})"


class Message(models.Model):
    STATUS_CHOICES = [("sent", "sent"), ("delivered", "delivered"), ("read", "read")]

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="messages_sent")
    body = models.TextField()
    attachment_key = models.CharField(max_length=512, blank=True, default="")
    attachment_type = models.CharField(max_length=64, blank=True, default="")
    attachment_name = models.CharField(max_length=256, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="sent")
    created_at = models.DateTimeField(auto_now_add=True)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["conversation", "created_at"], name="idx_msg_conv_created"),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Msg({self.sender_id}): {self.body[:20]}"


class GroupConversation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    course = models.OneToOneField(
        GroupCourse,
        on_delete=models.CASCADE,
        related_name="group_conversation",
    )
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"GroupConv({self.course_id})"


class GroupParticipant(models.Model):
    class Role(models.TextChoices):
        TUTOR = "tutor", "Tutor"
        STUDENT = "student", "Student"

    conversation = models.ForeignKey(
        GroupConversation,
        on_delete=models.CASCADE,
        related_name="participants",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_chat_participations",
    )
    role = models.CharField(max_length=16, choices=Role.choices)
    joined_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["conversation", "user"], name="uniq_group_participant"),
        ]
        indexes = [
            models.Index(fields=["conversation", "role"], name="idx_group_part_role"),
            models.Index(fields=["user", "role"], name="idx_group_part_user"),
        ]

    def __str__(self) -> str:
        return f"GroupParticipant({self.conversation_id}:{self.user_id})"


class GroupMessage(models.Model):
    STATUS_CHOICES = [
        ("sent", "sent"),
        ("delivered", "delivered"),
        ("read", "read"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        GroupConversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_messages_sent",
    )
    body = models.TextField()
    attachment_key = models.CharField(max_length=512, blank=True, default="")
    attachment_type = models.CharField(max_length=64, blank=True, default="")
    attachment_name = models.CharField(max_length=256, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="sent")
    created_at = models.DateTimeField(auto_now_add=True)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["conversation", "created_at"], name="idx_gmsg_conv_created"),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"GroupMsg({self.sender_id}): {self.body[:20]}"


class GroupMessageRead(models.Model):
    message = models.ForeignKey(
        GroupMessage,
        on_delete=models.CASCADE,
        related_name="read_receipts",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_message_reads",
    )
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["message", "user"], name="uniq_group_message_reader"),
        ]
        indexes = [
            models.Index(fields=["user", "read_at"], name="idx_gmsg_read_user"),
            models.Index(fields=["message", "read_at"], name="idx_gmsg_read_msg"),
        ]

    def __str__(self) -> str:
        return f"GroupMessageRead({self.message_id}:{self.user_id})"
