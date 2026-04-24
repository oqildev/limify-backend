from __future__ import annotations

import json
import os
import logging
from typing import Any

import redis


logger = logging.getLogger("chat.events")


def _redis_client() -> redis.Redis:
    return redis.Redis.from_url(_get_redis_url(), decode_responses=True)


def _redis_prefix() -> str:
    return os.getenv("REDIS_KEY_PREFIX", "limify")


def unread_key(scope: str, conversation_id: int | str, user_id: int) -> str:
    return f"{_redis_prefix()}:chat:unread:{scope}:{conversation_id}:{user_id}"


def increment_unread(scope: str, conversation_id: int | str, user_ids: list[int], amount: int = 1) -> None:
    if not user_ids or amount <= 0:
        return
    client = _redis_client()
    ttl_sec = int(os.getenv("CHAT_UNREAD_TTL_SEC", str(60 * 60 * 24 * 30)))
    try:
        pipe = client.pipeline()
        for user_id in user_ids:
            key = unread_key(scope, conversation_id, user_id)
            pipe.incrby(key, amount)
            pipe.expire(key, ttl_sec)
        pipe.execute()
    except Exception:
        pass


def decrement_unread(scope: str, conversation_id: int | str, user_id: int, amount: int = 1) -> None:
    if amount <= 0:
        return
    client = _redis_client()
    key = unread_key(scope, conversation_id, user_id)
    try:
        current = client.get(key)
        current_int = int(current) if current is not None else 0
        next_val = max(0, current_int - amount)
        client.set(key, next_val)
    except Exception:
        pass


def clear_unread(scope: str, conversation_id: int | str, user_id: int) -> None:
    client = _redis_client()
    try:
        client.delete(unread_key(scope, conversation_id, user_id))
    except Exception:
        pass


def get_unread_count(scope: str, conversation_id: int | str, user_id: int) -> int:
    """Return the unread count for a user in a specific conversation."""
    client = _redis_client()
    try:
        val = client.get(unread_key(scope, conversation_id, user_id))
        return int(val) if val is not None else 0
    except Exception:
        return 0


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


def publish_chat_event(
    *,
    event_type: str,
    conversation_id: int | str,
    payload: dict[str, Any],
    raw: bool | None = None,
    sender_user_id: int | None = None,
) -> int:
    client = _redis_client()

    message: dict[str, Any] = {
        "type": event_type,
        "conversationId": str(conversation_id),
        "payload": payload,
    }
    if raw is not None:
        message["raw"] = raw
    if sender_user_id is not None:
        message["senderUserId"] = sender_user_id

    try:
        published = int(client.publish("chat.events", json.dumps(message)))
        if published == 0:
            logger.warning(
                "chat.events publish had zero subscribers",
                extra={
                    "event_type": event_type,
                    "conversation_id": str(conversation_id),
                },
            )
        return published
    except Exception:
        logger.exception(
            "chat.events publish failed",
            extra={
                "event_type": event_type,
                "conversation_id": str(conversation_id),
            },
        )
        return 0
