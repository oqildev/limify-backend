from datetime import datetime
import uuid

from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework import status
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.db import transaction
from django.db.models import Q, OuterRef, Subquery, DateTimeField
from django.db.models.functions import Coalesce
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes
from django.core.exceptions import ObjectDoesNotExist
from django.contrib.auth import get_user_model

from .models import (
    Conversation,
    GroupConversation,
    GroupMessage,
    GroupMessageRead,
    GroupParticipant,
    Message,
)
from .serializers import (
    ConversationCreateSerializer,
    ConversationSerializer,
    GroupConversationCreateSerializer,
    GroupConversationSerializer,
    GroupMessageCreateSerializer,
    GroupMessageSerializer,
    MessageCreateSerializer,
    MessageSerializer,
    UnifiedConversationListItemSerializer,
)
from courses.models import CourseSubscription, GroupCourse
from .services import (
    clear_unread,
    decrement_unread,
    get_unread_count,
    increment_unread,
    publish_chat_event,
)
from core.response import created_response, item_response, paginated_response, success_response
from core.storage import generate_presigned_s3_put, generate_presigned_s3_url
from core.utils_files import sanitize_filename, build_key
from authapp.models import AuditLog
from notifications.services.in_app import create_in_app_notification


User = get_user_model()


def _get_conversation(conversation_id: uuid.UUID) -> Conversation | None:
    try:
        return Conversation.objects.get(public_id=conversation_id, is_deleted=False)
    except Conversation.DoesNotExist:
        return None


def _is_participant(conv: Conversation, user_id: int) -> bool:
    return user_id in (conv.student_id, conv.tutor_id)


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


def _get_group_course(course_id) -> GroupCourse | None:
    try:
        return GroupCourse.objects.select_related("tutor", "tutor__user").get(id=course_id)
    except GroupCourse.DoesNotExist:
        return None


def _group_role_for_user(course: GroupCourse, user_id: int) -> str | None:
    if course.tutor and course.tutor.user_id == user_id:
        return GroupParticipant.Role.TUTOR
    is_student = CourseSubscription.objects.filter(
        course=course,
        student_id=user_id,
        status__in=[
            CourseSubscription.Status.ACTIVE,
            CourseSubscription.Status.TRIAL,
        ],
    ).exists()
    return GroupParticipant.Role.STUDENT if is_student else None


def _is_tutor_user(user) -> bool:
    return getattr(user, "tutor_profile", None) is not None


def _ensure_group_participant(conv: GroupConversation, user_id: int, role: str) -> None:
    participant, _ = GroupParticipant.objects.get_or_create(
        conversation=conv,
        user_id=user_id,
        defaults={"role": role},
    )
    if participant.role != role:
        participant.role = role
        participant.save(update_fields=["role"])
    return participant


def _is_inactive_group_participant(conv: GroupConversation, user_id: int) -> bool:
    participant = GroupParticipant.objects.filter(conversation=conv, user_id=user_id).first()
    return bool(participant and not participant.is_active)


def _active_group_user_ids(conv: GroupConversation) -> list[int]:
    return list(
        GroupParticipant.objects.filter(conversation=conv, is_active=True).values_list("user_id", flat=True)
    )


# ──────────────────────────────────────────────────────────────────────────────
# Conversation List   GET /v1/conversations
# ──────────────────────────────────────────────────────────────────────────────

class ConversationListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List user's conversations (1:1 + group)",
        parameters=[
            OpenApiParameter(name="cursor", type=OpenApiTypes.DATETIME, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="limit", type=OpenApiTypes.INT, location=OpenApiParameter.QUERY),
        ],
        responses={200: UnifiedConversationListItemSerializer(many=True)},
    )
    def get(self, request):
        user_id = request.user.id

        limit_raw = request.GET.get("limit")
        try:
            limit = int(limit_raw) if limit_raw else 20
        except ValueError:
            return Response({"detail": "Invalid limit", "code": "INVALID_LIMIT"}, status=400)
        limit = max(1, min(limit, 100))

        cursor_raw = request.GET.get("cursor")
        cursor_dt = None
        if cursor_raw:
            cursor_dt = parse_datetime(cursor_raw)
            if cursor_dt is None:
                return Response({"detail": "Invalid cursor", "code": "INVALID_CURSOR"}, status=400)
            if timezone.is_naive(cursor_dt):
                cursor_dt = timezone.make_aware(cursor_dt, timezone=timezone.utc)

        fetch_limit = min(max(limit * 3, 60), 300)

        direct_qs = (
            Conversation.objects
            .filter(Q(tutor_id=user_id) | Q(student_id=user_id), is_deleted=False)
            .select_related(
                "tutor",
                "student",
                "tutor__tutor_profile",
                "tutor__student_profile",
                "student__tutor_profile",
                "student__student_profile",
            )
            .annotate(effective_last_at=Coalesce("last_message_at", "created_at", output_field=DateTimeField()))
            .order_by("-effective_last_at", "-id")
        )
        if cursor_dt:
            direct_qs = direct_qs.filter(effective_last_at__lt=cursor_dt)
        direct_items = list(direct_qs[:fetch_limit])

        latest_group_message_qs = GroupMessage.objects.filter(
            conversation_id=OuterRef("pk"),
            is_deleted=False,
        ).order_by("-created_at")

        group_qs = (
            GroupConversation.objects
            .filter(is_deleted=False)
            .filter(
                Q(course__tutor__user_id=user_id)
                | Q(
                    course__subscriptions__student_id=user_id,
                    course__subscriptions__status__in=[
                        CourseSubscription.Status.ACTIVE,
                        CourseSubscription.Status.TRIAL,
                    ],
                )
            )
            .select_related("course", "course__tutor", "course__tutor__user")
            .annotate(
                latest_message_at=Subquery(latest_group_message_qs.values("created_at")[:1], output_field=DateTimeField()),
                effective_last_at=Coalesce(
                    Subquery(latest_group_message_qs.values("created_at")[:1], output_field=DateTimeField()),
                    "created_at",
                    output_field=DateTimeField(),
                ),
                latest_message_body=Subquery(latest_group_message_qs.values("body")[:1]),
            )
            .order_by("-effective_last_at", "-created_at")
            .distinct()
        )
        if cursor_dt:
            group_qs = group_qs.filter(effective_last_at__lt=cursor_dt)
        group_items = list(group_qs[:fetch_limit])

        combined_items = []

        for conv in direct_items:
            combined_items.append({
                "conversationType": "direct",
                "conversationId": str(conv.public_id),
                "id": str(conv.public_id),
                "tutorId": conv.tutor_id,
                "studentId": conv.student_id,
                "courseId": None,
                "courseName": None,
                "lastMessageAt": conv.last_message_at,
                "lastMessageBody": conv.last_message_body,
                "createdAt": conv.created_at,
                "peer": {
                    "id": conv.student_id if conv.tutor_id == user_id else conv.tutor_id,
                    "uuid": _user_uuid(conv.student if conv.tutor_id == user_id else conv.tutor),
                    "firstName": conv.student.first_name if conv.tutor_id == user_id else conv.tutor.first_name,
                    "lastName": conv.student.last_name if conv.tutor_id == user_id else conv.tutor.last_name,
                    "role": "student" if conv.tutor_id == user_id else "tutor",
                    "avatarUrl": _avatar_url_for_role(
                        conv.student if conv.tutor_id == user_id else conv.tutor,
                        "student" if conv.tutor_id == user_id else "tutor",
                    ),
                },
                "unreadCount": get_unread_count("direct", conv.id, user_id),
                "_sortAt": conv.effective_last_at,
            })

        for conv in group_items:
            if _is_inactive_group_participant(conv, user_id):
                continue
            combined_items.append({
                "conversationType": "group",
                "conversationId": str(conv.id),
                "id": str(conv.id),
                "tutorId": conv.course.tutor.user_id,
                "studentId": None,
                "courseId": conv.course_id,
                "courseName": conv.course.title,
                "lastMessageAt": conv.latest_message_at,
                "lastMessageBody": conv.latest_message_body or "",
                "createdAt": conv.created_at,
                "peer": None,
                "unreadCount": get_unread_count("group", conv.id, user_id),
                "_sortAt": conv.effective_last_at,
            })

        min_dt = timezone.make_aware(datetime.min)
        combined_items.sort(key=lambda item: item["_sortAt"] or min_dt, reverse=True)

        has_more = len(combined_items) > limit
        page_items = combined_items[:limit]
        for item in page_items:
            item.pop("_sortAt", None)

        next_cursor = None
        if has_more:
            next_item = combined_items[limit]
            sort_at = next_item.get("_sortAt")
            next_cursor = sort_at.isoformat() if sort_at else None

        return paginated_response(
            items=UnifiedConversationListItemSerializer(page_items, many=True).data,
            next_cursor=next_cursor,
            limit=limit,
            has_more=has_more,
        )


# ──────────────────────────────────────────────────────────────────────────────
# Internal: Membership check for NestJS
# GET /v1/internal/conversations/<id>/members/<userId>/
# ──────────────────────────────────────────────────────────────────────────────

class InternalConversationMembershipView(APIView):
    """
    Internal endpoint called by NestJS to validate whether a user
    is a member of a conversation. No JWT required — should be protected
    at network/infra level (internal service mesh, API key, etc.).
    """
    permission_classes = []  # internal-only; protect at infra level
    authentication_classes = []

    @extend_schema(
        summary="Check if userId is a member of conversation (internal)",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
            OpenApiParameter(name="user_id", type=OpenApiTypes.STR, location=OpenApiParameter.PATH),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request, conversation_id: uuid.UUID, user_id):
        conv = _get_conversation(conversation_id)
        if not conv:
            return Response({"isMember": False}, status=200)

        resolved_user_id: int | None
        if isinstance(user_id, int):
            resolved_user_id = user_id
        else:
            raw = str(user_id)
            if raw.isdigit():
                resolved_user_id = int(raw)
            else:
                resolved_user_id = User.objects.filter(uuid=raw).values_list("id", flat=True).first()

        is_member = bool(resolved_user_id and resolved_user_id in (conv.tutor_id, conv.student_id))
        return Response({"isMember": is_member, "conversationId": str(conv.public_id)}, status=200)


class ConversationCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Create or get a 1:1 conversation",
        request=ConversationCreateSerializer,
        responses={200: ConversationSerializer, 201: ConversationSerializer},
    )
    def post(self, request):
        serializer = ConversationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tutor_id = serializer.validated_data["tutorId"]
        student_id = serializer.validated_data["studentId"]

        if request.user.id not in (tutor_id, student_id):
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)

        conv, created = Conversation.objects.get_or_create(
            tutor_id=tutor_id,
            student_id=student_id,
            defaults={"is_deleted": False},
        )
        if conv.is_deleted:
            conv.is_deleted = False
            conv.deleted_at = None
            conv.save(update_fields=["is_deleted", "deleted_at"])
        payload = ConversationSerializer(conv).data
        if created:
            return created_response(payload)
        return item_response(payload)


class GroupConversationCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Create or get a group conversation for a course",
        request=GroupConversationCreateSerializer,
        responses={200: GroupConversationSerializer, 201: GroupConversationSerializer},
    )
    def post(self, request):
        if not _is_tutor_user(request.user):
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)

        serializer = GroupConversationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        course = _get_group_course(serializer.validated_data["courseId"])
        if not course:
            return Response({"detail": "Course not found", "code": "COURSE_NOT_FOUND"}, status=404)

        role = _group_role_for_user(course, request.user.id)
        if not role:
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)

        conv, created = GroupConversation.objects.get_or_create(course=course, defaults={"is_deleted": False})
        if conv.is_deleted:
            conv.is_deleted = False
            conv.deleted_at = None
            conv.save(update_fields=["is_deleted", "deleted_at"])
        _ensure_group_participant(conv, request.user.id, role)

        payload = GroupConversationSerializer(conv).data
        if created:
            return created_response(payload)
        return item_response(payload)


class ConversationAttachmentPresignView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'uploads_presign'

    @extend_schema(
        summary="Presign upload URL for a chat attachment",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
        ],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string"},
                    "contentType": {"type": "string"},
                    "contentLength": {"type": "integer"},
                    "messageId": {"type": "string", "nullable": True},
                },
                "required": ["filename", "contentType", "contentLength"],
            }
        },
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request, conversation_id):
        # AuthZ: the user must be a participant of the conversation
        conv = _get_conversation(conversation_id)
        if not conv:
            return Response({"detail": "Conversation not found"}, status=404)
        if request.user.id not in (conv.student_id, conv.tutor_id):
            return Response({"detail": "Forbidden"}, status=403)

        filename = request.data.get("filename") or "file"
        content_type = request.data.get("contentType")
        content_length = int(request.data.get("contentLength") or 0)
        message_id = request.data.get("messageId")

        if not content_type or content_length <= 0:
            return Response({"detail": "Invalid params"}, status=400)

        # Size limit enforcement
        max_mb = getattr(settings, 'UPLOAD_MAX_SIZE_MB', 200)
        if content_length > max_mb * 1024 * 1024:
            return Response({"detail": f"Max size is {max_mb} MB"}, status=413)

        safe_name = sanitize_filename(filename)
        # Key format (private): private/chat/{conversationId}/{messageId or 'tmp'}/{filename}
        mid = message_id or "tmp"
        key = build_key("private", "chat", str(conversation_id), mid, safe_name)

        cache_control = 'private, max-age=0, no-cache'
        sse = settings.AWS_SSE or None
        expires = getattr(settings, 'PRESIGNED_EXPIRES_SEC', 600)
        upload_url = generate_presigned_s3_put(
            key=key,
            content_type=content_type,
            content_length=content_length,
            expires=expires,
            cache_control=cache_control,
            sse='AES256' if (sse and sse.upper() in {'SSE-S3', 'AES256'}) else None,
        )
        if not upload_url:
            return Response({"ok": False, "reason": "presign_failed"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        try:
            AuditLog.write(
                "chat.upload.presign",
                user=request.user,
                entity="conversation",
                entity_id=str(conversation_id),
                meta={"filename": safe_name, "size": content_length, "contentType": content_type},
            )
        except Exception:
            pass

        return Response({
            "uploadUrl": upload_url,
            "key": key,
            "expiresIn": expires,
        })


class ConversationAttachmentDownloadPresignView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'uploads_presign'

    @extend_schema(
        summary="Presign download URL for a chat attachment (private)",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
            OpenApiParameter(name="key", type=OpenApiTypes.STR, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="download", type=OpenApiTypes.BOOL, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="filename", type=OpenApiTypes.STR, location=OpenApiParameter.QUERY),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request, conversation_id: uuid.UUID):
        key = request.GET.get("key")
        if not key:
            return Response({"detail": "key is required"}, status=400)

        # AuthZ: the user must be a participant of the conversation
        conv = _get_conversation(conversation_id)
        if not conv:
            return Response({"detail": "Conversation not found"}, status=404)
        if request.user.id not in (conv.student_id, conv.tutor_id):
            return Response({"detail": "Forbidden"}, status=403)

        expected_prefix = build_key("private", "chat", str(conversation_id)) + "/"
        if not str(key).startswith(expected_prefix):
            return Response({"detail": "Invalid key"}, status=400)

        expires = getattr(settings, 'PRESIGNED_EXPIRES_SEC', 600)
        download_raw = str(request.GET.get("download") or "").strip().lower()
        force_download = download_raw in {"1", "true", "yes", "y"}
        filename = sanitize_filename((request.GET.get("filename") or key.rsplit("/", 1)[-1]).strip()) or "file"
        response_content_disposition = f'attachment; filename="{filename}"' if force_download else None
        url = generate_presigned_s3_url(
            key=key,
            expires=expires,
            response_content_disposition=response_content_disposition,
        )
        if not url:
            return Response({"ok": False, "reason": "presign_failed"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        try:
            AuditLog.write(
                "chat.download.presign",
                user=request.user,
                entity="conversation",
                entity_id=str(conversation_id),
                meta={"key": key},
            )
        except Exception:
            pass

        return Response({
            "url": url,
            "expiresIn": expires,
            "disposition": "attachment" if force_download else "inline",
            "filename": filename,
        })


class ConversationMessageCollectionView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List messages in a conversation",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
            OpenApiParameter(name="cursor", type=OpenApiTypes.DATETIME, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="limit", type=OpenApiTypes.INT, location=OpenApiParameter.QUERY),
        ],
        responses={200: MessageSerializer(many=True)},
    )
    def get(self, request, conversation_id: uuid.UUID):
        conv = _get_conversation(conversation_id)
        if not conv:
            return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)
        if not _is_participant(conv, request.user.id):
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)

        limit_raw = request.GET.get("limit")
        try:
            limit = int(limit_raw) if limit_raw else 20
        except ValueError:
            return Response({"detail": "Invalid limit", "code": "INVALID_LIMIT"}, status=400)
        limit = max(1, min(limit, 100))

        cursor_raw = request.GET.get("cursor")
        cursor_dt = None
        if cursor_raw:
            cursor_dt = parse_datetime(cursor_raw)
            if cursor_dt is None:
                return Response({"detail": "Invalid cursor", "code": "INVALID_CURSOR"}, status=400)
            if timezone.is_naive(cursor_dt):
                cursor_dt = timezone.make_aware(cursor_dt, timezone=timezone.utc)

        qs = (
            Message.objects
            .filter(conversation=conv, is_deleted=False)
            .select_related("sender", "conversation")
            .order_by("-created_at", "-id")
        )
        if cursor_dt:
            qs = qs.filter(created_at__lt=cursor_dt)

        items = list(qs[: limit + 1])
        has_more = len(items) > limit
        if has_more:
            items = items[:limit]

        next_cursor = items[-1].created_at.isoformat() if items and has_more else None
        return paginated_response(
            items=MessageSerializer(items, many=True).data,
            next_cursor=next_cursor,
            limit=limit,
            has_more=has_more,
        )

    @extend_schema(
        summary="Create a message in a conversation",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
        ],
        request=MessageCreateSerializer,
        responses={201: MessageSerializer},
    )
    def post(self, request, conversation_id: uuid.UUID):
        serializer = MessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        conv = _get_conversation(conversation_id)
        if not conv:
            tutor_id = serializer.validated_data.get("tutorId")
            student_id = serializer.validated_data.get("studentId")
            if tutor_id and student_id:
                if request.user.id not in (tutor_id, student_id):
                    return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)
                conv, _ = Conversation.objects.get_or_create(
                    tutor_id=tutor_id,
                    student_id=student_id,
                    defaults={"is_deleted": False},
                )
                if conv.is_deleted:
                    conv.is_deleted = False
                    conv.deleted_at = None
                    conv.save(update_fields=["is_deleted", "deleted_at"])
            else:
                return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)

        if not _is_participant(conv, request.user.id):
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)

        body = serializer.validated_data["body"]
        with transaction.atomic():
            msg = Message.objects.create(
                conversation=conv,
                sender=request.user,
                body=body,
                attachment_key=serializer.validated_data.get("attachmentKey", ""),
                attachment_type=serializer.validated_data.get("attachmentType", ""),
                attachment_name=serializer.validated_data.get("attachmentName", ""),
                status="sent",
            )

            # Update conversation last-message metadata
            now = msg.created_at
            conv.last_message_at = now
            conv.last_message_body = body[:200]
            conv.save(update_fields=["last_message_at", "last_message_body"])

            recipient_user_ids = [uid for uid in [conv.tutor_id, conv.student_id] if uid != request.user.id]
            increment_unread("direct", conv.id, recipient_user_ids)

            # Redis payload matching chat.md spec
            payload = {
                "avatarUrl": _avatar_url_for_role(msg.sender, "tutor" if msg.sender_id == conv.tutor_id else "student"),
                "id": str(msg.id),
                "messageId": str(msg.id),
                "conversationId": str(conv.public_id),
                "senderId": msg.sender_id,
                "sender": {
                    "id": msg.sender_id,
                    "uuid": _user_uuid(msg.sender),
                    "firstName": msg.sender.first_name,
                    "lastName": msg.sender.last_name,
                    "role": "tutor" if msg.sender_id == conv.tutor_id else "student",
                    "avatarUrl": _avatar_url_for_role(msg.sender, "tutor" if msg.sender_id == conv.tutor_id else "student"),
                },
                "senderRole": "tutor" if msg.sender_id == conv.tutor_id else "student",
                "body": msg.body,
                "content": msg.body,
                "createdAt": msg.created_at.isoformat(),
            }
            if msg.attachment_key:
                payload["attachmentKey"] = msg.attachment_key
                payload["attachmentType"] = msg.attachment_type
                payload["attachmentName"] = msg.attachment_name
            transaction.on_commit(
                lambda: publish_chat_event(event_type="message:new", conversation_id=conv.public_id, payload=payload)
            )
            for recipient_user_id in recipient_user_ids:
                create_in_app_notification(
                    user_id=recipient_user_id,
                    notif_type="chat.message.new",
                    title_key="NOTIF_CHAT_NEW_MESSAGE_TITLE",
                    body_key="NOTIF_CHAT_NEW_MESSAGE_BODY",
                    payload={
                        "title": "Yangi xabar",
                        "conversationId": str(conv.public_id),
                        "messageId": str(msg.id),
                        "senderId": msg.sender_id,
                        "preview": body[:120],
                    },
                )

        return created_response(MessageSerializer(msg).data)


class ConversationMessageDeliveredView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Mark message as delivered",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
            OpenApiParameter(name="message_id", type=OpenApiTypes.INT, location=OpenApiParameter.PATH),
        ],
        responses={200: MessageSerializer},
    )
    def post(self, request, conversation_id: uuid.UUID, message_id: int):
        conv = _get_conversation(conversation_id)
        if not conv:
            return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)
        if not _is_participant(conv, request.user.id):
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)

        try:
            msg = Message.objects.get(id=message_id, conversation=conv, is_deleted=False)
        except Message.DoesNotExist:
            return Response({"detail": "Message not found", "code": "MESSAGE_NOT_FOUND"}, status=404)

        if request.user.id == msg.sender_id:
            return Response({"detail": "Forbidden", "code": "MESSAGE_STATUS_FORBIDDEN"}, status=403)

        order = {"sent": 0, "delivered": 1, "read": 2}
        updated = order.get(msg.status, 0) < order["delivered"]
        if updated:
            with transaction.atomic():
                msg.status = "delivered"
                msg.save(update_fields=["status"])

        if updated:
            payload = {
                "messageId": str(msg.id),
                "userId": request.user.id,
                "deliveredAt": timezone.now().isoformat(),
            }
            transaction.on_commit(
                lambda: publish_chat_event(event_type="message:delivered", conversation_id=conv.public_id, payload=payload)
            )

        return item_response(MessageSerializer(msg).data)


class ConversationMessageReadView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Mark message as read",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
            OpenApiParameter(name="message_id", type=OpenApiTypes.INT, location=OpenApiParameter.PATH),
        ],
        responses={200: MessageSerializer},
    )
    def post(self, request, conversation_id: uuid.UUID, message_id: int):
        conv = _get_conversation(conversation_id)
        if not conv:
            return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)
        if not _is_participant(conv, request.user.id):
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)

        try:
            msg = Message.objects.get(id=message_id, conversation=conv, is_deleted=False)
        except Message.DoesNotExist:
            return Response({"detail": "Message not found", "code": "MESSAGE_NOT_FOUND"}, status=404)

        if request.user.id == msg.sender_id:
            return Response({"detail": "Forbidden", "code": "MESSAGE_STATUS_FORBIDDEN"}, status=403)

        order = {"sent": 0, "delivered": 1, "read": 2}
        updated = order.get(msg.status, 0) < order["read"]
        if updated:
            with transaction.atomic():
                msg.status = "read"
                msg.save(update_fields=["status"])
                clear_unread("direct", conv.id, request.user.id)

        if updated:
            payload = {
                "messageId": str(msg.id),
                "userId": request.user.id,
                "readAt": timezone.now().isoformat(),
            }
            transaction.on_commit(
                lambda: publish_chat_event(event_type="message:read", conversation_id=conv.public_id, payload=payload)
            )

        return item_response(MessageSerializer(msg).data)


class ConversationSoftDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Hard delete a 1:1 conversation (tutor only)",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def delete(self, request, conversation_id: uuid.UUID):
        conv = _get_conversation(conversation_id)
        if not conv:
            return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)
        if not _is_participant(conv, request.user.id):
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)
        if request.user.id != conv.tutor_id:
            return Response({"detail": "Forbidden", "code": "CONVERSATION_DELETE_FORBIDDEN"}, status=403)

        with transaction.atomic():
            conv.delete()
        return success_response()


class ConversationMessageSoftDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Soft delete a 1:1 message",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
            OpenApiParameter(name="message_id", type=OpenApiTypes.INT, location=OpenApiParameter.PATH),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def delete(self, request, conversation_id: uuid.UUID, message_id: int):
        conv = _get_conversation(conversation_id)
        if not conv:
            return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)
        if not _is_participant(conv, request.user.id):
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)

        try:
            msg = Message.objects.get(id=message_id, conversation=conv, is_deleted=False)
        except Message.DoesNotExist:
            return Response({"detail": "Message not found", "code": "MESSAGE_NOT_FOUND"}, status=404)

        if request.user.id != msg.sender_id:
            return Response({"detail": "Forbidden", "code": "MESSAGE_DELETE_FORBIDDEN"}, status=403)

        with transaction.atomic():
            msg.is_deleted = True
            msg.deleted_at = timezone.now()
            msg.save(update_fields=["is_deleted", "deleted_at"])

        return success_response()


class GroupConversationMessageCollectionView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List messages in a group conversation",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
            OpenApiParameter(name="cursor", type=OpenApiTypes.DATETIME, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="limit", type=OpenApiTypes.INT, location=OpenApiParameter.QUERY),
        ],
        responses={200: GroupMessageSerializer(many=True)},
    )
    def get(self, request, conversation_id):
        conv = GroupConversation.objects.select_related("course", "course__tutor", "course__tutor__user").filter(id=conversation_id, is_deleted=False).first()
        if not conv:
            return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)

        role = _group_role_for_user(conv.course, request.user.id)
        if not role:
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)
        if _is_inactive_group_participant(conv, request.user.id):
            return Response({"detail": "You have left this conversation", "code": "CONVERSATION_LEFT"}, status=403)
        _ensure_group_participant(conv, request.user.id, role)

        limit_raw = request.GET.get("limit")
        try:
            limit = int(limit_raw) if limit_raw else 20
        except ValueError:
            return Response({"detail": "Invalid limit", "code": "INVALID_LIMIT"}, status=400)
        limit = max(1, min(limit, 100))

        cursor_raw = request.GET.get("cursor")
        cursor_dt = None
        if cursor_raw:
            cursor_dt = parse_datetime(cursor_raw)
            if cursor_dt is None:
                return Response({"detail": "Invalid cursor", "code": "INVALID_CURSOR"}, status=400)
            if timezone.is_naive(cursor_dt):
                cursor_dt = timezone.make_aware(cursor_dt, timezone=timezone.utc)

        qs = (
            GroupMessage.objects
            .filter(conversation=conv, is_deleted=False)
            .select_related("sender", "conversation__course__tutor")
            .order_by("-created_at", "-id")
        )
        if cursor_dt:
            qs = qs.filter(created_at__lt=cursor_dt)

        items = list(qs[: limit + 1])
        has_more = len(items) > limit
        if has_more:
            items = items[:limit]

        next_cursor = items[-1].created_at.isoformat() if items and has_more else None
        return paginated_response(
            items=GroupMessageSerializer(items, many=True).data,
            next_cursor=next_cursor,
            limit=limit,
            has_more=has_more,
        )

    @extend_schema(
        summary="Create a message in a group conversation",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
        ],
        request=GroupMessageCreateSerializer,
        responses={201: GroupMessageSerializer},
    )
    def post(self, request, conversation_id):
        serializer = GroupMessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        conv = GroupConversation.objects.select_related("course", "course__tutor", "course__tutor__user").filter(id=conversation_id, is_deleted=False).first()
        if not conv:
            course_id = serializer.validated_data.get("courseId")
            if not course_id:
                return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)
            if not _is_tutor_user(request.user):
                return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)
            course = _get_group_course(course_id)
            if not course:
                return Response({"detail": "Course not found", "code": "COURSE_NOT_FOUND"}, status=404)
            role = _group_role_for_user(course, request.user.id)
            if not role:
                return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)
            conv, _ = GroupConversation.objects.get_or_create(course=course, defaults={"is_deleted": False})
            if conv.is_deleted:
                conv.is_deleted = False
                conv.deleted_at = None
                conv.save(update_fields=["is_deleted", "deleted_at"])
            _ensure_group_participant(conv, request.user.id, role)
        else:
            role = _group_role_for_user(conv.course, request.user.id)
            if not role:
                return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)
            if _is_inactive_group_participant(conv, request.user.id):
                return Response({"detail": "You have left this conversation", "code": "CONVERSATION_LEFT"}, status=403)
            _ensure_group_participant(conv, request.user.id, role)

        with transaction.atomic():
            msg = GroupMessage.objects.create(
                conversation=conv,
                sender=request.user,
                body=serializer.validated_data["body"],
                attachment_key=serializer.validated_data.get("attachmentKey", ""),
                attachment_type=serializer.validated_data.get("attachmentType", ""),
                attachment_name=serializer.validated_data.get("attachmentName", ""),
                status="sent",
            )

            recipient_user_ids = [user_id for user_id in _active_group_user_ids(conv) if user_id != request.user.id]
            increment_unread("group", conv.id, recipient_user_ids)

            # Redis payload matching chat.md spec
            payload = {
                "avatarUrl": _avatar_url_for_role(msg.sender, "tutor" if msg.sender_id == conv.course.tutor.user_id else "student"),
                "id": str(msg.id),
                "messageId": str(msg.id),
                "conversationId": str(conv.id),
                "senderId": msg.sender_id,
                "sender": {
                    "id": msg.sender_id,
                    "uuid": _user_uuid(msg.sender),
                    "firstName": msg.sender.first_name,
                    "lastName": msg.sender.last_name,
                    "role": "tutor" if msg.sender_id == conv.course.tutor.user_id else "student",
                    "avatarUrl": _avatar_url_for_role(msg.sender, "tutor" if msg.sender_id == conv.course.tutor.user_id else "student"),
                },
                "senderRole": "tutor" if msg.sender_id == conv.course.tutor.user_id else "student",
                "body": msg.body,
                "content": msg.body,
                "createdAt": msg.created_at.isoformat(),
            }
            if msg.attachment_key:
                payload["attachmentKey"] = msg.attachment_key
                payload["attachmentType"] = msg.attachment_type
                payload["attachmentName"] = msg.attachment_name
            transaction.on_commit(
                lambda: publish_chat_event(event_type="message:new", conversation_id=conv.id, payload=payload)
            )
            for recipient_user_id in recipient_user_ids:
                create_in_app_notification(
                    user_id=recipient_user_id,
                    notif_type="chat.group_message.new",
                    title_key="NOTIF_CHAT_NEW_GROUP_MESSAGE_TITLE",
                    body_key="NOTIF_CHAT_NEW_GROUP_MESSAGE_BODY",
                    payload={
                        "title": "Guruh chatida yangi xabar",
                        "conversationId": str(conv.id),
                        "messageId": str(msg.id),
                        "senderId": msg.sender_id,
                        "preview": msg.body[:120],
                    },
                )

        return created_response(GroupMessageSerializer(msg).data)


class GroupConversationMessageDeliveredView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Mark group message as delivered",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
            OpenApiParameter(name="message_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
        ],
        responses={200: GroupMessageSerializer},
    )
    def post(self, request, conversation_id, message_id):
        conv = GroupConversation.objects.select_related("course", "course__tutor", "course__tutor__user").filter(id=conversation_id, is_deleted=False).first()
        if not conv:
            return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)
        role = _group_role_for_user(conv.course, request.user.id)
        if not role:
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)
        if _is_inactive_group_participant(conv, request.user.id):
            return Response({"detail": "You have left this conversation", "code": "CONVERSATION_LEFT"}, status=403)
        _ensure_group_participant(conv, request.user.id, role)

        try:
            msg = GroupMessage.objects.get(id=message_id, conversation_id=conversation_id, is_deleted=False)
        except GroupMessage.DoesNotExist:
            return Response({"detail": "Message not found", "code": "MESSAGE_NOT_FOUND"}, status=404)

        if request.user.id == msg.sender_id:
            return Response({"detail": "Forbidden", "code": "MESSAGE_STATUS_FORBIDDEN"}, status=403)

        order = {"sent": 0, "delivered": 1, "read": 2}
        updated = order.get(msg.status, 0) < order["delivered"]
        if updated:
            with transaction.atomic():
                msg.status = "delivered"
                msg.save(update_fields=["status"])

        if updated:
            payload = {
                "messageId": str(msg.id),
                "userId": request.user.id,
                "deliveredAt": timezone.now().isoformat(),
            }
            transaction.on_commit(
                lambda: publish_chat_event(event_type="message:delivered", conversation_id=conv.id, payload=payload)
            )

        return item_response(GroupMessageSerializer(msg).data)


class GroupConversationMessageReadView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Mark group message as read",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
            OpenApiParameter(name="message_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
        ],
        responses={200: GroupMessageSerializer},
    )
    def post(self, request, conversation_id, message_id):
        conv = GroupConversation.objects.select_related("course", "course__tutor", "course__tutor__user").filter(id=conversation_id, is_deleted=False).first()
        if not conv:
            return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)
        role = _group_role_for_user(conv.course, request.user.id)
        if not role:
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)
        if _is_inactive_group_participant(conv, request.user.id):
            return Response({"detail": "You have left this conversation", "code": "CONVERSATION_LEFT"}, status=403)
        _ensure_group_participant(conv, request.user.id, role)

        try:
            msg = GroupMessage.objects.get(id=message_id, conversation_id=conversation_id, is_deleted=False)
        except GroupMessage.DoesNotExist:
            return Response({"detail": "Message not found", "code": "MESSAGE_NOT_FOUND"}, status=404)

        if request.user.id == msg.sender_id:
            return Response({"detail": "Forbidden", "code": "MESSAGE_STATUS_FORBIDDEN"}, status=403)

        order = {"sent": 0, "delivered": 1, "read": 2}
        updated = order.get(msg.status, 0) < order["read"]
        if updated:
            with transaction.atomic():
                msg.status = "read"
                msg.save(update_fields=["status"])
                GroupMessageRead.objects.get_or_create(message=msg, user=request.user)
                decrement_unread("group", conv.id, request.user.id, amount=1)

        if updated:
            payload = {
                "messageId": str(msg.id),
                "userId": request.user.id,
                "readAt": timezone.now().isoformat(),
            }
            payload["readByCount"] = msg.read_receipts.count()
            transaction.on_commit(
                lambda: publish_chat_event(event_type="message:read", conversation_id=conv.id, payload=payload)
            )

        return item_response(GroupMessageSerializer(msg).data)


class GroupConversationSoftDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Hard delete a group conversation (tutor only)",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def delete(self, request, conversation_id):
        conv = GroupConversation.objects.select_related("course", "course__tutor", "course__tutor__user").filter(id=conversation_id, is_deleted=False).first()
        if not conv:
            return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)

        role = _group_role_for_user(conv.course, request.user.id)
        if role != GroupParticipant.Role.TUTOR:
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)

        with transaction.atomic():
            conv.delete()
        return success_response()


class GroupConversationLeaveView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Leave a group conversation (student only)",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request, conversation_id):
        conv = GroupConversation.objects.select_related("course", "course__tutor", "course__tutor__user").filter(id=conversation_id, is_deleted=False).first()
        if not conv:
            return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)

        role = _group_role_for_user(conv.course, request.user.id)
        if role != GroupParticipant.Role.STUDENT:
            return Response({"detail": "Forbidden", "code": "CONVERSATION_LEAVE_FORBIDDEN"}, status=403)

        participant = _ensure_group_participant(conv, request.user.id, role)
        if not participant.is_active:
            return success_response()

        with transaction.atomic():
            participant.is_active = False
            participant.save(update_fields=["is_active"])
            clear_unread("group", conv.id, request.user.id)

        return success_response()


class GroupConversationMessageSoftDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Soft delete a group message",
        parameters=[
            OpenApiParameter(name="conversation_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
            OpenApiParameter(name="message_id", type=OpenApiTypes.UUID, location=OpenApiParameter.PATH),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def delete(self, request, conversation_id, message_id):
        conv = GroupConversation.objects.select_related("course", "course__tutor", "course__tutor__user").filter(id=conversation_id, is_deleted=False).first()
        if not conv:
            return Response({"detail": "Conversation not found", "code": "CONVERSATION_NOT_FOUND"}, status=404)
        role = _group_role_for_user(conv.course, request.user.id)
        if not role:
            return Response({"detail": "Forbidden", "code": "CONVERSATION_FORBIDDEN"}, status=403)
        if _is_inactive_group_participant(conv, request.user.id):
            return Response({"detail": "You have left this conversation", "code": "CONVERSATION_LEFT"}, status=403)

        try:
            msg = GroupMessage.objects.get(id=message_id, conversation_id=conversation_id, is_deleted=False)
        except GroupMessage.DoesNotExist:
            return Response({"detail": "Message not found", "code": "MESSAGE_NOT_FOUND"}, status=404)

        can_delete = request.user.id == msg.sender_id or role == GroupParticipant.Role.TUTOR
        if not can_delete:
            return Response({"detail": "Forbidden", "code": "MESSAGE_DELETE_FORBIDDEN"}, status=403)

        with transaction.atomic():
            msg.is_deleted = True
            msg.deleted_at = timezone.now()
            msg.save(update_fields=["is_deleted", "deleted_at"])
        return success_response()
