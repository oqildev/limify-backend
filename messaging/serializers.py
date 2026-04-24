from __future__ import annotations

from rest_framework import serializers
from django.core.exceptions import ObjectDoesNotExist

from .models import (
    Conversation,
    GroupConversation,
    GroupMessage,
    Message,
)


def _avatar_url_for_role(user, role: str) -> str | None:
    try:
        if role == "tutor":
            profile = user.tutor_profile
        else:
            profile = user.student_profile
        return getattr(profile, "avatar_url", None) or None
    except ObjectDoesNotExist:
        return None
    except Exception:
        return None


def _user_uuid(user) -> str | None:
    value = getattr(user, "uuid", None)
    return str(value) if value else None


# ---------------------------------------------------------------------------
# 1:1 Message
# ---------------------------------------------------------------------------

class MessageCreateSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=5000, required=False, allow_blank=True, default="")
    attachmentKey = serializers.CharField(max_length=512, required=False, default="")
    attachmentType = serializers.CharField(max_length=64, required=False, default="")
    attachmentName = serializers.CharField(max_length=256, required=False, default="")
    tutorId = serializers.IntegerField(required=False)
    studentId = serializers.IntegerField(required=False)

    def validate(self, attrs):
        tutor_id = attrs.get("tutorId")
        student_id = attrs.get("studentId")
        if (tutor_id is None) != (student_id is None):
            raise serializers.ValidationError("tutorId and studentId must be provided together")
        body = (attrs.get("body") or "").strip()
        attachment_key = (attrs.get("attachmentKey") or "").strip()
        if not body and not attachment_key:
            raise serializers.ValidationError("Either body or attachmentKey is required")
        return attrs


class MessageSerializer(serializers.ModelSerializer):
    messageId = serializers.IntegerField(source="id", read_only=True)
    conversationId = serializers.UUIDField(source="conversation.public_id", read_only=True)
    senderId = serializers.IntegerField(source="sender_id", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    attachmentKey = serializers.CharField(source="attachment_key", read_only=True)
    attachmentType = serializers.CharField(source="attachment_type", read_only=True)
    attachmentName = serializers.CharField(source="attachment_name", read_only=True)
    sender = serializers.SerializerMethodField()
    senderRole = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = [
            "messageId", "conversationId", "senderId",
            "sender", "senderRole",
            "body", "status", "createdAt",
            "attachmentKey", "attachmentType", "attachmentName",
        ]

    def get_sender(self, obj: Message) -> dict:
        role = self.get_senderRole(obj)
        return {
            "id": obj.sender_id,
            "uuid": _user_uuid(obj.sender),
            "firstName": obj.sender.first_name,
            "lastName": obj.sender.last_name,
            "role": role,
            "avatarUrl": _avatar_url_for_role(obj.sender, role),
        }

    def get_senderRole(self, obj: Message) -> str:
        return "tutor" if obj.sender_id == obj.conversation.tutor_id else "student"


# ---------------------------------------------------------------------------
# 1:1 Conversation
# ---------------------------------------------------------------------------

class _PeerSerializer(serializers.Serializer):
    """Minimal info about the other party in a 1:1 conversation."""
    id = serializers.IntegerField()
    uuid = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    firstName = serializers.CharField()
    lastName = serializers.CharField()
    role = serializers.CharField(required=False)
    avatarUrl = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class ConversationSerializer(serializers.ModelSerializer):
    """Basic conversation (create / single-item responses)."""
    id = serializers.UUIDField(source="public_id", read_only=True)
    tutorId = serializers.IntegerField(source="tutor_id", read_only=True)
    studentId = serializers.IntegerField(source="student_id", read_only=True)
    lastMessageAt = serializers.DateTimeField(source="last_message_at", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = Conversation
        fields = ["id", "tutorId", "studentId", "lastMessageAt", "createdAt"]


class ConversationListSerializer(serializers.ModelSerializer):
    """Rich serializer for conversation list — includes peer info, last message preview, unread count."""
    id = serializers.UUIDField(source="public_id", read_only=True)
    tutorId = serializers.IntegerField(source="tutor_id", read_only=True)
    studentId = serializers.IntegerField(source="student_id", read_only=True)
    lastMessageAt = serializers.DateTimeField(source="last_message_at", read_only=True)
    lastMessageBody = serializers.CharField(source="last_message_body", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    peer = serializers.SerializerMethodField()
    unreadCount = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = [
            "id", "tutorId", "studentId",
            "lastMessageAt", "lastMessageBody", "createdAt",
            "peer", "unreadCount",
        ]

    def get_peer(self, obj: Conversation) -> dict:
        request = self.context.get("request")
        if not request:
            return {}
        me = request.user.id
        peer = obj.student if obj.tutor_id == me else obj.tutor
        return {
            "id": peer.id,
            "uuid": _user_uuid(peer),
            "firstName": peer.first_name,
            "lastName": peer.last_name,
        }

    def get_unreadCount(self, obj: Conversation) -> int:
        """Pull unread count from annotation or Redis fallback."""
        return getattr(obj, "_unread_count", 0)


class UnifiedConversationListItemSerializer(serializers.Serializer):
    conversationType = serializers.ChoiceField(choices=["direct", "group"])
    conversationId = serializers.CharField()
    id = serializers.CharField()
    tutorId = serializers.IntegerField(required=False, allow_null=True)
    studentId = serializers.IntegerField(required=False, allow_null=True)
    courseId = serializers.UUIDField(required=False, allow_null=True)
    courseName = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    lastMessageAt = serializers.DateTimeField(required=False, allow_null=True)
    lastMessageBody = serializers.CharField(required=False, allow_blank=True)
    createdAt = serializers.DateTimeField(required=False, allow_null=True)
    peer = _PeerSerializer(required=False, allow_null=True)
    unreadCount = serializers.IntegerField()


class ConversationCreateSerializer(serializers.Serializer):
    tutorId = serializers.IntegerField()
    studentId = serializers.IntegerField()

    def validate(self, attrs):
        if attrs.get("tutorId") == attrs.get("studentId"):
            raise serializers.ValidationError("tutorId and studentId must be different")
        return attrs


# ---------------------------------------------------------------------------
# Group Conversation
# ---------------------------------------------------------------------------

class GroupConversationCreateSerializer(serializers.Serializer):
    courseId = serializers.UUIDField()


class GroupConversationSerializer(serializers.ModelSerializer):
    courseId = serializers.UUIDField(source="course_id", read_only=True)
    tutorId = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)

    class Meta:
        model = GroupConversation
        fields = ["id", "courseId", "tutorId", "createdAt", "updatedAt"]

    def get_tutorId(self, obj: GroupConversation) -> int:
        return obj.course.tutor.user_id


class GroupMessageCreateSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=5000, required=False, allow_blank=True, default="")
    attachmentKey = serializers.CharField(max_length=512, required=False, default="")
    attachmentType = serializers.CharField(max_length=64, required=False, default="")
    attachmentName = serializers.CharField(max_length=256, required=False, default="")
    courseId = serializers.UUIDField(required=False)

    def validate(self, attrs):
        body = (attrs.get("body") or "").strip()
        attachment_key = (attrs.get("attachmentKey") or "").strip()
        if not body and not attachment_key:
            raise serializers.ValidationError("Either body or attachmentKey is required")
        return attrs


class GroupMessageSerializer(serializers.ModelSerializer):
    messageId = serializers.UUIDField(source="id", read_only=True)
    conversationId = serializers.UUIDField(source="conversation_id", read_only=True)
    senderId = serializers.IntegerField(source="sender_id", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    attachmentKey = serializers.CharField(source="attachment_key", read_only=True)
    attachmentType = serializers.CharField(source="attachment_type", read_only=True)
    attachmentName = serializers.CharField(source="attachment_name", read_only=True)
    sender = serializers.SerializerMethodField()
    senderRole = serializers.SerializerMethodField()

    class Meta:
        model = GroupMessage
        fields = [
            "messageId", "conversationId", "senderId",
            "sender", "senderRole",
            "body", "status", "createdAt",
            "attachmentKey", "attachmentType", "attachmentName",
        ]

    def get_sender(self, obj: GroupMessage) -> dict:
        role = self.get_senderRole(obj)
        return {
            "id": obj.sender_id,
            "uuid": _user_uuid(obj.sender),
            "firstName": obj.sender.first_name,
            "lastName": obj.sender.last_name,
            "role": role,
            "avatarUrl": _avatar_url_for_role(obj.sender, role),
        }

    def get_senderRole(self, obj: GroupMessage) -> str:
        return "tutor" if obj.sender_id == obj.conversation.course.tutor.user_id else "student"
