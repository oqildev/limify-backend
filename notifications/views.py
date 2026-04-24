# notifications/views.py
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.db import transaction
from rest_framework import serializers
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from drf_spectacular.utils import extend_schema, OpenApiResponse
from core.problem import problem
from core.response import paginated_response, item_response, success_response
from notifications.models import Notification
from notifications.services.realtime import publish_notification_event, publish_unread_count_event

@extend_schema(
    request=None,   # hech qanday body kutilmaydi
    responses={200: OpenApiResponse(description="Eskiz provider health OK/FAIL")},
    tags=["Integrations"], summary="SMS provider health"
)
class SmsHealthView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        # bu yerda haqiqiy tekshiruv (token olish) bo‘lishi mumkin
        return Response({"provider": "eskiz", "ok": True}, status=200)


class NotificationReadSerializer(serializers.Serializer):
    ids = serializers.ListField(
        child=serializers.UUIDField(),
        allow_empty=False,
    )


class MeNotificationsListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        limit_raw = request.GET.get("limit")
        try:
            limit = int(limit_raw) if limit_raw else 20
        except ValueError:
            return problem(400, "VALIDATION_ERROR", "invalid limit", request=request)
        limit = max(1, min(limit, 50))

        cursor_raw = request.GET.get("cursor")
        cursor_dt = None
        if cursor_raw:
            cursor_dt = parse_datetime(cursor_raw)
            if cursor_dt is None:
                return problem(400, "VALIDATION_ERROR", "invalid cursor", request=request)
            if timezone.is_naive(cursor_dt):
                cursor_dt = timezone.make_aware(cursor_dt, timezone=timezone.utc)

        qs = Notification.objects.filter(user=request.user).order_by("-created_at", "-id")
        if cursor_dt:
            qs = qs.filter(created_at__lt=cursor_dt)

        rows = list(qs[: limit + 1])
        has_more = len(rows) > limit
        if has_more:
            rows = rows[:limit]

        next_cursor = rows[-1].created_at.isoformat() if rows and has_more else None
        unread = Notification.objects.filter(user=request.user, read_at__isnull=True).count()
        items = [
            {
                "id": str(n.id),
                "type": n.type,
                "titleKey": n.title_key,
                "bodyKey": n.body_key,
                "payload": n.payload,
                "channel": n.channel,
                "status": n.status,
                "readAt": n.read_at,
                "createdAt": n.created_at,
            }
            for n in rows
        ]
        return paginated_response(
            items=items,
            next_cursor=next_cursor,
            limit=limit,
            has_more=has_more,
            extra={"unread": unread},
        )


class MeNotificationsUnreadCountView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        unread = Notification.objects.filter(user=request.user, read_at__isnull=True).count()
        return item_response({"unread": unread})


class MeNotificationsReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = NotificationReadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        ids = serializer.validated_data["ids"]
        now = timezone.now()
        updated = Notification.objects.filter(
            user=request.user,
            id__in=ids,
            read_at__isnull=True,
        ).update(read_at=now, status=Notification.Status.READ)
        unread = Notification.objects.filter(user=request.user, read_at__isnull=True).count()

        if updated > 0:
            transaction.on_commit(
                lambda: publish_notification_event(
                    event_type="notification:read",
                    user_id=request.user.id,
                    payload={
                        "ids": [str(i) for i in ids],
                        "readAt": now.isoformat(),
                        "updated": updated,
                        "unread": unread,
                    },
                )
            )
            transaction.on_commit(
                lambda: publish_unread_count_event(user_id=request.user.id, unread=unread)
            )

        return success_response(data={"updated": updated, "unread": unread})


class MeNotificationsReadAllView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        now = timezone.now()
        updated = Notification.objects.filter(
            user=request.user,
            read_at__isnull=True,
        ).update(read_at=now, status=Notification.Status.READ)

        if updated > 0:
            transaction.on_commit(
                lambda: publish_notification_event(
                    event_type="notification:read-all",
                    user_id=request.user.id,
                    payload={
                        "readAt": now.isoformat(),
                        "updated": updated,
                        "unread": 0,
                    },
                )
            )
            transaction.on_commit(
                lambda: publish_unread_count_event(user_id=request.user.id, unread=0)
            )

        return success_response(data={"updated": updated, "unread": 0})
