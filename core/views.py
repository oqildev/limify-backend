from django.http import JsonResponse
import os
import uuid
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from rest_framework import status
from django.conf import settings

from .storage import generate_presigned_s3_put, public_cdn_url_for_key
from .onboarding import resolve_onboarding, student_state, tutor_state, steps_catalog
from authapp.models import AuditLog
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiResponse
from drf_spectacular.types import OpenApiTypes

def healthz(request):
    return JsonResponse({"status": "ok"}, status=200)


class OnboardingStatusView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Get onboarding status",
        parameters=[
            OpenApiParameter(name="role", description="Force role context (student|tutor)", required=False, type=str)
        ],
        responses={200: OpenApiResponse(description="Onboarding state with next step")},
    )
    def get(self, request):
        # query param ?role=student|tutor ixtiyoriy
        role = request.GET.get("role")
        if role == "student":
            state = student_state(request.user)
        elif role == "tutor":
            state = tutor_state(request.user)
        else:
            state = resolve_onboarding(request.user) or {"role": None, "next": "start", "completed": False}
        return Response({"onboarding": state})


class OnboardingStepsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="List onboarding step catalogs for roles", responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        return Response(steps_catalog())


class UploadPresignView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'uploads_presign'

    @extend_schema(
        summary="Generate S3 presigned PUT for generic uploads",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "purpose": {"type": "string", "description": "Upload purpose (e.g. tutor_avatar, tutor_intro_video)"},
                    "filename": {"type": "string", "description": "Original file name (optional)"},
                    "key": {"type": "string", "description": "Target object key in bucket (legacy mode)"},
                    "contentType": {"type": "string"},
                    "contentLength": {"type": "integer"},
                },
                "required": ["contentType", "contentLength"],
            }
        },
        responses={200: OpenApiTypes.OBJECT}
    )
    def post(self, request):
        purpose = (request.data.get("purpose") or "").strip()
        filename = (request.data.get("filename") or "").strip()
        key = (request.data.get("key") or "").strip()
        content_type = (request.data.get("contentType") or "").strip()
        content_length = int(request.data.get("contentLength") or 0)

        if not content_type or content_length <= 0:
            return Response({
                "type": "https://api.limify.uz/errors/presign-invalid",
                "title": "Invalid presign request",
                "status": 400,
                "detail": "contentType and contentLength are required",
                "code": "PRESIGN_INVALID",
            }, status=400)

        # Resolve key from purpose (preferred) or fallback to legacy key mode
        ext = ""
        if filename:
            _, ext = os.path.splitext(filename)
            ext = (ext or "").lower()
            if len(ext) > 12:
                ext = ""
        if not ext:
            # Fallback for common types
            if content_type == "image/jpeg":
                ext = ".jpg"
            elif content_type == "image/png":
                ext = ".png"
            elif content_type == "image/webp":
                ext = ".webp"
            elif content_type in {"video/mp4", "video/quicktime"}:
                ext = ".mp4" if content_type == "video/mp4" else ".mov"

        max_mb = getattr(settings, 'UPLOAD_MAX_SIZE_MB', 200)
        if purpose in {"tutor_avatar", "student_avatar", "avatar"}:
            max_mb = 5
        elif purpose in {"tutor_intro_video", "intro_video"}:
            max_mb = min(max_mb, 200)

        if purpose:
            if purpose in {"tutor_avatar", "student_avatar", "avatar"}:
                if not content_type.startswith('image/'):
                    return Response({
                        "type": "https://api.limify.uz/errors/file-type",
                        "title": "Unsupported content type",
                        "status": 415,
                        "detail": content_type,
                        "code": "FILE_TYPE_UNSUPPORTED",
                    }, status=415)
                key = f"avatars/{request.user.id}/{uuid.uuid4().hex}{ext or '.jpg'}"
            elif purpose in {"tutor_intro_video", "intro_video"}:
                if not content_type.startswith('video/'):
                    return Response({
                        "type": "https://api.limify.uz/errors/file-type",
                        "title": "Unsupported content type",
                        "status": 415,
                        "detail": content_type,
                        "code": "FILE_TYPE_UNSUPPORTED",
                    }, status=415)
                key = f"intro-videos/{request.user.id}/{uuid.uuid4().hex}{ext or '.mp4'}"
            else:
                return Response({
                    "type": "https://api.limify.uz/errors/presign-purpose",
                    "title": "Unsupported purpose",
                    "status": 400,
                    "detail": purpose,
                    "code": "PRESIGN_PURPOSE_UNSUPPORTED",
                }, status=400)

        if not key:
            return Response({
                "type": "https://api.limify.uz/errors/presign-invalid",
                "title": "Invalid presign request",
                "status": 400,
                "detail": "purpose or key must be provided",
                "code": "PRESIGN_INVALID",
            }, status=400)

        # Legacy key mode security: only allow user-scoped keys for now
        if not purpose:
            allowed_prefixes = (
                f"avatars/{request.user.id}/",
                f"intro-videos/{request.user.id}/",
            )
            if not key.startswith(allowed_prefixes):
                return Response({
                    "type": "https://api.limify.uz/errors/presign-key",
                    "title": "Forbidden key",
                    "status": 403,
                    "detail": "Key must be under your own avatars/ or intro-videos/ prefix",
                    "code": "PRESIGN_KEY_FORBIDDEN",
                }, status=403)

        # Limits and MIME validation (basic)
        if content_length > max_mb * 1024 * 1024:
            return Response({
                "type": "https://api.limify.uz/errors/file-too-large",
                "title": "File too large",
                "status": 413,
                "detail": f"Max size is {max_mb} MB",
                "code": "FILE_TOO_LARGE",
            }, status=413)
        # simple allowlist (only for legacy mode; purpose-specific checks already ran above)
        if not purpose:
            allowed = (
                content_type.startswith('image/') or
                content_type in {'application/pdf', 'video/mp4', 'video/quicktime'} or
                content_type.startswith('video/')
            )
            if not allowed:
                return Response({
                    "type": "https://api.limify.uz/errors/file-type",
                    "title": "Unsupported content type",
                    "status": 415,
                    "detail": content_type,
                    "code": "FILE_TYPE_UNSUPPORTED",
                }, status=415)

        # Cache strategy
        cache_control = None
        if key.startswith('avatars/') or key.startswith('intro-videos/'):
            cache_control = 'public, max-age=86400'
        elif key.startswith('static/'):
            cache_control = 'public, max-age=31536000, immutable'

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

        public_url = public_cdn_url_for_key(key)
        # Audit log
        try:
            AuditLog.write(
                "uploads.presign",
                user=request.user,
                entity="uploads",
                entity_id=key,
                meta={"contentType": content_type, "size": content_length},
            )
        except Exception:
            pass

        return Response({
            "uploadUrl": upload_url,
            "key": key,
            "publicUrl": public_url,
            "expiresIn": expires,
        })
