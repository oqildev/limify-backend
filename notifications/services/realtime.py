from __future__ import annotations

import json
import os
from typing import Any

import redis


def _get_redis_url() -> str:
    for key in ("REDIS_PUBSUB_URL", "REDIS_URL", "REDIS_CACHE_URL", "CELERY_BROKER_URL"):
        value = os.getenv(key)
        if value:
            return value

    host = os.getenv("REDIS_HOST", "localhost")
    port = os.getenv("REDIS_PORT", "6379")
    password = os.getenv("REDIS_PASSWORD")
    ssl_enabled = os.getenv("REDIS_SSL", "false").lower() == "true"
    scheme = "rediss" if ssl_enabled else "redis"
    auth = f":{password}@" if password else ""
    return f"{scheme}://{auth}{host}:{port}"


def _redis_client() -> redis.Redis:
    return redis.Redis.from_url(_get_redis_url(), decode_responses=True)


def publish_notification_event(*, event_type: str, user_id: int, payload: dict[str, Any]) -> int:
    message = {
        "type": event_type,
        "userId": str(user_id),
        "payload": payload,
    }
    try:
        return int(_redis_client().publish("notifications.events", json.dumps(message)))
    except Exception:
        return 0


def publish_unread_count_event(*, user_id: int, unread: int) -> int:
    return publish_notification_event(
        event_type="notification:unread-count",
        user_id=user_id,
        payload={"unread": int(unread)},
    )
