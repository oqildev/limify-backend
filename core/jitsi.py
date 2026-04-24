from __future__ import annotations

from datetime import datetime

import jwt
from django.conf import settings


def _display_name_for_user(user) -> str:
    full_name = (getattr(user, "get_full_name", lambda: "")() or "").strip()
    if full_name:
        return full_name

    first = (getattr(user, "first_name", "") or "").strip()
    last = (getattr(user, "last_name", "") or "").strip()
    name = f"{first} {last}".strip()
    if name:
        return name

    email = (getattr(user, "email", "") or "").strip()
    if email:
        return email

    phone = (getattr(user, "phone", "") or "").strip()
    if phone:
        return phone

    return str(getattr(user, "id", ""))


def generate_jitsi_jwt(*, user, room: str, exp: datetime, moderator: bool) -> str:
    secret = getattr(settings, "JITSI_JWT_SECRET", "")
    if not secret:
        raise RuntimeError("JITSI JWT secret is not configured (JWT_APP_SECRET)")

    domain = getattr(settings, "JITSI_DOMAIN", "")
    if not domain:
        raise RuntimeError("JITSI domain is not configured (JITSI_DOMAIN)")

    issuer = getattr(settings, "JITSI_JWT_ISSUER", "")
    audience = getattr(settings, "JITSI_JWT_AUDIENCE", "")

    payload = {
        "iss": issuer,
        "aud": audience,
        "sub": domain,
        "room": room,
        "exp": int(exp.timestamp()),
        "context": {
            "user": {
                "id": f"u_{getattr(user, 'id', '')}",
                "name": _display_name_for_user(user),
                "email": (getattr(user, "email", "") or ""),
                "moderator": bool(moderator),
            }
        },
    }

    token = jwt.encode(payload, secret, algorithm="HS256")
    if isinstance(token, bytes):
        token = token.decode("utf-8")
    return token
