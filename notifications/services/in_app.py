from __future__ import annotations

from typing import Any

from django.db import transaction
from django.utils import timezone

from notifications.models import Notification
from notifications.services.realtime import publish_notification_event, publish_unread_count_event


def create_in_app_notification(
    *,
    user_id: int,
    notif_type: str,
    title_key: str = "",
    body_key: str = "",
    payload: dict[str, Any] | None = None,
    publish_realtime: bool = True,
) -> Notification:
    payload_data = payload or {}
    notification = Notification.objects.create(
        user_id=user_id,
        type=notif_type,
        title_key=title_key,
        body_key=body_key,
        payload=payload_data,
        channel=Notification.Channel.IN_APP,
        status=Notification.Status.SENT,
        sent_at=timezone.now(),
    )

    if publish_realtime:
        def _publish():
            publish_notification_event(
                event_type="notification:new",
                user_id=user_id,
                payload={
                    "id": str(notification.id),
                    "type": notification.type,
                    "titleKey": notification.title_key,
                    "bodyKey": notification.body_key,
                    "channel": notification.channel,
                    "status": notification.status,
                    "payload": notification.payload,
                    "createdAt": notification.created_at.isoformat(),
                },
            )
            unread = Notification.objects.filter(user_id=user_id, read_at__isnull=True).count()
            publish_unread_count_event(user_id=user_id, unread=unread)

        transaction.on_commit(_publish)

    return notification
