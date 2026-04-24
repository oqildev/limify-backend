from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.http import HttpRequest, HttpResponse


def _normalize_samesite(value: str) -> str:
    v = (value or "").strip()
    if not v:
        return "Lax"
    v_low = v.lower()
    if v_low in {"lax", "strict", "none"}:
        return v_low.capitalize() if v_low != "none" else "None"
    return "Lax"


def _effective_samesite() -> str:
    secure = bool(getattr(settings, "AUTH_COOKIE_SECURE", False))
    samesite = _normalize_samesite(getattr(settings, "AUTH_COOKIE_SAMESITE", "Lax"))
    # Browsers reject SameSite=None without Secure.
    if samesite == "None" and not secure:
        return "Lax"
    return samesite


def _effective_cookie_domain(request: HttpRequest | None) -> str | None:
    configured = (getattr(settings, "AUTH_COOKIE_DOMAIN", "") or "").strip()
    if not configured:
        return None

    # If backend is serving localhost/127.0.0.1, a configured domain like
    # ".limify.uz" would cause browsers to reject Set-Cookie.
    if request is not None:
        host = (request.get_host() or "").split(":", 1)[0].strip().lower()
        if host in {"localhost", "127.0.0.1", "0.0.0.0"} or host.endswith(".localhost"):
            return None

    return configured


def set_auth_cookies(
    response: HttpResponse,
    *,
    request: HttpRequest | None = None,
    access_token: str | None,
    refresh_token: str | None,
) -> HttpResponse:
    domain = _effective_cookie_domain(request)
    path = getattr(settings, "AUTH_COOKIE_PATH", "/")
    secure = bool(getattr(settings, "AUTH_COOKIE_SECURE", False))
    samesite = _effective_samesite()

    if access_token is not None:
        response.set_cookie(
            getattr(settings, "AUTH_ACCESS_COOKIE_NAME", "access_token"),
            access_token,
            httponly=True,
            secure=secure,
            samesite=samesite,
            domain=domain,
            path=path,
            max_age=int(getattr(settings, "SIMPLE_JWT").get("ACCESS_TOKEN_LIFETIME", timedelta(minutes=15)).total_seconds()),
        )

    if refresh_token is not None:
        response.set_cookie(
            getattr(settings, "AUTH_REFRESH_COOKIE_NAME", "refresh_token"),
            refresh_token,
            httponly=True,
            secure=secure,
            samesite=samesite,
            domain=domain,
            path=path,
            max_age=int(getattr(settings, "SIMPLE_JWT").get("REFRESH_TOKEN_LIFETIME", timedelta(days=14)).total_seconds()),
        )

    return response


def clear_auth_cookies(response: HttpResponse, *, request: HttpRequest | None = None) -> HttpResponse:
    domain = _effective_cookie_domain(request)
    path = getattr(settings, "AUTH_COOKIE_PATH", "/")

    response.delete_cookie(getattr(settings, "AUTH_ACCESS_COOKIE_NAME", "access_token"), domain=domain, path=path)
    response.delete_cookie(getattr(settings, "AUTH_REFRESH_COOKIE_NAME", "refresh_token"), domain=domain, path=path)
    return response


def get_refresh_from_request(request) -> str | None:
    body_refresh = None
    try:
        body_refresh = request.data.get("refresh") or request.data.get("refreshToken")
    except Exception:
        body_refresh = None

    if body_refresh:
        return body_refresh

    return request.COOKIES.get(getattr(settings, "AUTH_REFRESH_COOKIE_NAME", "refresh_token"))
