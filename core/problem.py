"""RFC 7807 (application/problem+json) DRF exception handler.

Transforms DRF / Django exceptions into a consistent problem+json response:
{
  "type": "https://api.limify.uz/errors/auth-invalid-otp",
  "title": "Invalid OTP code",
  "status": 400,
  "detail": "OTP invalid",
  "code": "AUTH_INVALID_OTP",
  "fields": { ... optional serializer error mapping ... }
}

Multi-language support:
- Reads Accept-Language header (uz, ru, en supported)
- Returns translated error messages based on language
"""
from __future__ import annotations
from typing import Any
import json
from rest_framework.views import exception_handler as drf_exception_handler
import traceback, sys
from rest_framework.response import Response
from rest_framework import status as http_status
from rest_framework.exceptions import ValidationError as DRFValidationError
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.utils import OperationalError
from django.http import JsonResponse

from core.translations import (
    get_language_from_request,
    get_current_language,
    t,
    get_title,
    ERROR_MESSAGES,
    ERROR_TITLES,
    DEFAULT_LANGUAGE,
)

_ERROR_BASE_URL = "https://api.limify.uz/errors/"  # could be settings based

_RESERVED_KEYS = {"type", "title", "status", "detail", "code", "fields"}
_DEFAULT_CODE_BY_STATUS = {
    400: "VALIDATION_ERROR",
    401: "NOT_AUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "FILE_TOO_LARGE",
    415: "FILE_TYPE_UNSUPPORTED",
    429: "TOO_MANY_REQUESTS",
    500: "INTERNAL_SERVER_ERROR",
    503: "SERVICE_UNAVAILABLE",
}

def _problem(type_slug: str, title: str, status_code: int, detail: str, *, code: str | None = None, fields: dict | None = None) -> dict:
    data: dict[str, Any] = {
        "type": f"{_ERROR_BASE_URL}{type_slug}",
        "title": title,
        "status": status_code,
        "detail": detail,
    }
    if code:
        data["code"] = code
    if fields:
        data["fields"] = fields
    return data


def _code_to_slug(code: str) -> str:
    return code.lower().replace(" ", "-").replace("_", "-")


def _extract_fields_from_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    fields: dict[str, Any] = {}
    for key, value in payload.items():
        if key in _RESERVED_KEYS:
            continue
        if isinstance(value, (list, tuple, dict)):
            fields[key] = value
    return fields or None


def normalize_problem_payload(payload: Any, *, status_code: int, lang: str) -> dict[str, Any]:
    code: str | None = None
    detail: str | None = None
    title: str | None = None
    fields: dict[str, Any] | None = None

    if isinstance(payload, dict):
        code_raw = payload.get("code")
        if isinstance(code_raw, str) and code_raw.strip():
            code = code_raw.strip()

        detail_raw = payload.get("detail")
        if isinstance(detail_raw, str) and detail_raw.strip():
            detail = detail_raw.strip()

        title_raw = payload.get("title")
        if isinstance(title_raw, str) and title_raw.strip():
            title = title_raw.strip()

        fields_raw = payload.get("fields")
        if isinstance(fields_raw, dict):
            fields = fields_raw
        else:
            fields = _extract_fields_from_payload(payload)

    elif isinstance(payload, list):
        detail = "; ".join(str(item) for item in payload)
    elif payload is not None:
        detail = str(payload)

    if not code:
        code = _DEFAULT_CODE_BY_STATUS.get(status_code)
        if not code:
            code = "INTERNAL_SERVER_ERROR" if status_code >= 500 else "ERROR"

    if not detail:
        if fields:
            detail = t("VALIDATION_ERROR", lang)
        elif code in ERROR_MESSAGES:
            detail = t(code, lang)
        else:
            detail = http_status.HTTP_STATUS_CODES.get(status_code, "Error")

    if not title:
        title = get_title(code, lang)

    return _problem(
        _code_to_slug(code),
        title,
        status_code,
        detail,
        code=code,
        fields=fields,
    )


class ProblemResponseMiddleware:
    """Normalize all /v1 error responses to RFC7807 application/problem+json."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if not getattr(request, "path", "").startswith("/v1/"):
            return response

        if getattr(response, "status_code", 200) < 400:
            return response

        content_type = (response.get("Content-Type") or "").lower()

        payload: Any = None
        if hasattr(response, "data"):
            payload = response.data
        elif "application/json" in content_type or "application/problem+json" in content_type:
            try:
                payload = json.loads(response.content.decode("utf-8") or "{}")
            except Exception:
                payload = {"detail": response.reason_phrase}

        if payload is None:
            return response

        lang = getattr(request, "lang", None) or get_language_from_request(request)
        normalized = normalize_problem_payload(payload, status_code=response.status_code, lang=lang)

        if hasattr(response, "data"):
            response.data = normalized
            response.content = json.dumps(normalized).encode("utf-8")
            response["Content-Type"] = "application/problem+json"
            return response

        return JsonResponse(normalized, status=response.status_code, content_type="application/problem+json")


def problem_exception_handler(exc, context):  # noqa: D401
    """Custom DRF exception handler returning RFC7807 objects with i18n support."""
    # Get language from request
    request = context.get("request") if context else None
    lang = get_language_from_request(request) if request else get_current_language()
    
    # First let DRF translate common exceptions
    response = drf_exception_handler(exc, context)

    # Map Django ValidationError to DRF style
    if isinstance(exc, DjangoValidationError) and response is None:
        response = Response({"detail": exc.message}, status=http_status.HTTP_400_BAD_REQUEST)

    if response is None:
        # Transient infra/connectivity failures (DB/Redis) => 503.
        # Avoid leaking internal details; keep client-facing message stable.
        if isinstance(exc, OperationalError):
            detail_503 = t("SERVICE_UNAVAILABLE", lang)
            title_503 = get_title("SERVICE_UNAVAILABLE", lang)
            return Response(
                _problem(
                    "service-unavailable",
                    title_503,
                    503,
                    detail_503,
                    code="SERVICE_UNAVAILABLE",
                ),
                status=503,
                content_type="application/problem+json",
            )
        try:
            from redis.exceptions import ConnectionError as RedisConnectionError  # type: ignore

            if isinstance(exc, RedisConnectionError):
                detail_503 = t("SERVICE_UNAVAILABLE", lang)
                title_503 = get_title("SERVICE_UNAVAILABLE", lang)
                return Response(
                    _problem(
                        "service-unavailable",
                        title_503,
                        503,
                        detail_503,
                        code="SERVICE_UNAVAILABLE",
                    ),
                    status=503,
                    content_type="application/problem+json",
                )
        except Exception:
            pass

        # Unhandled -> generic 500 (log traceback)
        traceback.print_exc(file=sys.stderr)
        detail_500 = t("INTERNAL_SERVER_ERROR", lang)
        title_500 = get_title("INTERNAL_SERVER_ERROR", lang)
        return Response(
            _problem("internal-server-error", title_500, 500, detail_500, code="INTERNAL_SERVER_ERROR"),
            status=500,
            content_type="application/problem+json",
        )

    status_code = response.status_code
    detail_obj = response.data

    # Serializer field errors
    fields = None
    detail_text = ""
    code = None
    if isinstance(detail_obj, dict):
        # DRF ValidationError shape or our custom {detail, code}
        if "detail" in detail_obj and isinstance(detail_obj["detail"], str):
            detail_text = detail_obj["detail"]
        else:
            # Collect any field errors; include scalar ErrorDetail by wrapping in list
            tmp_fields = {}
            from rest_framework.exceptions import ErrorDetail
            for k, v in detail_obj.items():
                # Do not treat reserved/meta keys as form fields.
                if k in {"code", "detail", "title", "type", "status"}:
                    continue
                if isinstance(v, (list, tuple)):
                    tmp_fields[k] = v
                elif isinstance(v, ErrorDetail):  # single error detail -> wrap
                    tmp_fields[k] = [v]
            fields = tmp_fields or None
            detail_text = t("VALIDATION_ERROR", lang)

        # Extract top-level machine error code if present.
        raw_code = detail_obj.get("code")
        from rest_framework.exceptions import ErrorDetail
        if isinstance(raw_code, str):
            code = raw_code
        elif isinstance(raw_code, ErrorDetail):
            code = str(raw_code)
        elif isinstance(raw_code, (list, tuple)) and len(raw_code) == 1:
            one = raw_code[0]
            if isinstance(one, ErrorDetail):
                code = str(one)
    elif isinstance(detail_obj, list):
        detail_text = "; ".join(map(str, detail_obj))
    else:
        detail_text = str(detail_obj)

    # If this is a validation error and no explicit code was provided, default it.
    if code is None and isinstance(exc, DRFValidationError):
        code = "VALIDATION_ERROR"

    # If we have a known error code, translate detail and title
    if code and code in ERROR_MESSAGES:
        detail_text = t(code, lang)
        title = get_title(code, lang)
    else:
        # Title heuristics - use translated version if available
        title = get_title(code, lang) if code else (detail_text.split(".\n")[0][:120] or "Error")
    
    # Always normalize to kebab-case for URLs.
    type_slug = (code or title).lower().replace(" ", "-").replace("_", "-")

    problem = _problem(type_slug, title, status_code, detail_text, code=code, fields=fields)
    if status_code >= 500:
        # log full traceback for server errors
        traceback.print_exc(file=sys.stderr)
    response.data = problem
    response["Content-Type"] = "application/problem+json"
    return response


def problem(
    status: int,
    code: str,
    detail: str | None = None,
    *,
    fields: dict | None = None,
    lang: str | None = None,
    request=None,
) -> Response:
    """Quick helper to return a RFC7807 problem response with i18n support.

    Args:
        status: HTTP status code
        code: Error code (e.g., "AUTH_INVALID_OTP")
        detail: Custom detail message. If None, uses translated message for code.
        lang: Language code. If None, tries to get from request or uses default.
        request: Optional request object to extract language from.

    Example: return problem(400, "AUTH_INVALID_OTP", request=request)
    """
    # Determine language
    if lang is None and request is not None:
        lang = get_language_from_request(request)
    if lang is None:
        lang = get_current_language()
    
    # Get translated detail and title
    translated_detail = t(code, lang) if detail is None else detail
    translated_title = get_title(code, lang)
    
    type_slug = code.lower().replace("_", "-")
    
    data = {
        "type": f"{_ERROR_BASE_URL}{type_slug}",
        "title": translated_title,
        "status": status,
        "detail": translated_detail,
        "code": code,
    }
    if fields:
        data["fields"] = fields
    return Response(data, status=status, content_type="application/problem+json")
