from __future__ import annotations

from django.conf import settings
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError


class CookieJWTAuthentication(JWTAuthentication):
    """JWT auth that also accepts access token from an HttpOnly cookie.

    Priority:
    1) Authorization: Bearer <token>
    2) Cookie: settings.AUTH_ACCESS_COOKIE_NAME

    This enables shared auth across subdomains when access token is set as
    Domain=.limify.uz.
    """

    def authenticate(self, request):  # type: ignore[override]
        header = self.get_header(request)
        if header is not None:
            return super().authenticate(request)

        cookie_name = getattr(settings, "AUTH_ACCESS_COOKIE_NAME", "access_token")
        raw_token = request.COOKIES.get(cookie_name)
        if not raw_token:
            return None

        # If cookie token is invalid/expired, return None instead of raising
        # This allows AllowAny views to work even with stale cookies
        try:
            validated_token = self.get_validated_token(raw_token)
            return self.get_user(validated_token), validated_token
        except (InvalidToken, TokenError):
            return None
