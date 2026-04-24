from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework import status
from core.response import list_response
from django.conf import settings
from drf_spectacular.utils import extend_schema
from drf_spectacular.types import OpenApiTypes
from core.storage import generate_presigned_s3_put, generate_presigned_s3_url
from core.utils_files import sanitize_filename, build_key
from authapp.models import AuditLog
from dashboard.permissions import IsTutor

from .models import TutorKycDocument


ALLOWED_KYC_CONTENT_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/jpg",
}


class KycDocumentPresignView(APIView):
    permission_classes = [IsTutor]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'uploads_presign'

    @extend_schema(
        summary="Presign upload URL for KYC document (private)",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "docId": {"type": "string", "enum": list(TutorKycDocument.DocType.values)},
                    "filename": {"type": "string"},
                    "contentType": {"type": "string"},
                    "contentLength": {"type": "integer"},
                },
                "required": ["docId", "filename", "contentType", "contentLength"],
            }
        },
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        doc_id = (request.data.get("docId") or "").strip()
        filename = request.data.get("filename") or "document"
        content_type = (request.data.get("contentType") or "").strip()
        content_length = int(request.data.get("contentLength") or 0)

        if not doc_id or not content_type or content_length <= 0:
            return Response({"detail": "Invalid params"}, status=400)

        if doc_id not in TutorKycDocument.DocType.values:
            return Response(
                {
                    "detail": "Invalid docId",
                    "code": "KYC_INVALID_DOC_ID",
                    "allowed": list(TutorKycDocument.DocType.values),
                },
                status=400,
            )

        if content_type not in ALLOWED_KYC_CONTENT_TYPES:
            return Response(
                {
                    "detail": "Invalid contentType",
                    "code": "KYC_INVALID_CONTENT_TYPE",
                    "allowed": sorted(ALLOWED_KYC_CONTENT_TYPES),
                },
                status=400,
            )

        max_mb = getattr(settings, 'UPLOAD_MAX_SIZE_MB', 200)
        if content_length > max_mb * 1024 * 1024:
            return Response({"detail": f"Max size is {max_mb} MB"}, status=413)

        safe_name = sanitize_filename(filename)
        # private/kyc/{userId}/{docId}.{ext}
        import os
        _, ext = os.path.splitext(safe_name)
        if not ext:
            ext = ".bin"
        import uuid
        key = build_key("private", "kyc", str(request.user.id), doc_id, f"{uuid.uuid4().hex}{ext}")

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
                "kyc.upload.presign",
                user=request.user,
                entity="kyc",
                entity_id=str(doc_id),
                meta={"filename": safe_name, "size": content_length, "contentType": content_type},
            )
        except Exception:
            pass

        # Do NOT expose public URL for KYC
        upload_headers = {
            "Content-Type": content_type,
            "Cache-Control": cache_control,
        }
        if sse and str(sse).upper() in {"SSE-S3", "AES256"}:
            upload_headers["x-amz-server-side-encryption"] = "AES256"

        return Response({
            "uploadUrl": upload_url,
            "key": key,
            "expiresIn": expires,
            "uploadHeaders": upload_headers,
        })


class KycDocumentDownloadPresignView(APIView):
    permission_classes = [IsTutor]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'uploads_presign'

    @extend_schema(
        summary="Presign download URL for KYC document (private)",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        key = request.GET.get("key")
        if not key:
            return Response({"detail": "key is required"}, status=400)

        expected_prefix = build_key("private", "kyc", str(request.user.id)) + "/"
        if not str(key).startswith(expected_prefix):
            return Response({"detail": "Invalid key"}, status=400)

        expires = getattr(settings, 'PRESIGNED_EXPIRES_SEC', 600)
        url = generate_presigned_s3_url(key=key, expires=expires)
        if not url:
            return Response({"ok": False, "reason": "presign_failed"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        try:
            AuditLog.write(
                "kyc.download.presign",
                user=request.user,
                entity="kyc",
                entity_id=str(request.user.id),
                meta={"key": key},
            )
        except Exception:
            pass

        return Response({"url": url, "expiresIn": expires})


class KycDocumentsView(APIView):
    """List and attach tutor KYC documents after direct S3 upload."""

    permission_classes = [IsTutor]

    @extend_schema(summary="List my KYC documents", responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        tp = request.user.tutor_profile
        items = []
        for d in tp.kyc_documents.all().order_by("-created_at"):
            items.append({
                "docId": d.doc_id,
                "key": d.key,
                "filename": d.filename or "",
                "contentType": d.content_type or "",
                "sizeBytes": int(d.size_bytes or 0),
                "status": d.status,
                "createdAt": d.created_at.isoformat(),
                "updatedAt": d.updated_at.isoformat(),
            })
        return list_response(items=items, extra={"kycStatus": tp.kyc_status})

    @extend_schema(
        summary="Attach a KYC document after upload",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "docId": {"type": "string", "enum": list(TutorKycDocument.DocType.values)},
                    "key": {"type": "string"},
                    "filename": {"type": "string"},
                    "contentType": {"type": "string"},
                    "sizeBytes": {"type": "integer"},
                },
                "required": ["docId", "key"],
            }
        },
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        tp = request.user.tutor_profile

        doc_id = (request.data.get("docId") or "").strip()
        key = (request.data.get("key") or "").strip()
        if not doc_id or not key:
            return Response({"detail": "docId and key are required"}, status=400)

        if doc_id not in TutorKycDocument.DocType.values:
            return Response(
                {
                    "detail": "Invalid docId",
                    "code": "KYC_INVALID_DOC_ID",
                    "allowed": list(TutorKycDocument.DocType.values),
                },
                status=400,
            )

        expected_prefix = build_key("private", "kyc", str(request.user.id)) + "/"
        if not key.startswith(expected_prefix):
            return Response({"detail": "Invalid key"}, status=400)

        filename = (request.data.get("filename") or "").strip()
        content_type = (request.data.get("contentType") or "").strip()
        if content_type and content_type not in ALLOWED_KYC_CONTENT_TYPES:
            return Response(
                {
                    "detail": "Invalid contentType",
                    "code": "KYC_INVALID_CONTENT_TYPE",
                    "allowed": sorted(ALLOWED_KYC_CONTENT_TYPES),
                },
                status=400,
            )
        try:
            size_bytes = int(request.data.get("sizeBytes") or 0)
        except Exception:
            size_bytes = 0

        d, created = TutorKycDocument.objects.get_or_create(
            tutor=tp,
            key=key,
            defaults={
                "doc_id": doc_id,
                "filename": filename,
                "content_type": content_type,
                "size_bytes": size_bytes,
                "status": "pending",
            },
        )
        if not created:
            # Idempotent update in case frontend re-attaches same key.
            if filename:
                d.filename = filename
            if content_type:
                d.content_type = content_type
            if size_bytes:
                d.size_bytes = size_bytes
            if d.status != "verified":
                d.status = "pending"
            d.save()

        # When docs are attached, tutor KYC should enter pending review unless already verified.
        if tp.kyc_status != "verified":
            if tp.kyc_status != "pending":
                tp.kyc_status = "pending"
                tp.save(update_fields=["kyc_status", "updated_at"])

        try:
            AuditLog.write(
                "kyc.document.attach",
                user=request.user,
                entity="tutor_profile",
                entity_id=str(tp.user_id),
                meta={"docId": doc_id, "key": key},
            )
        except Exception:
            pass

        return Response({
            "docId": d.doc_id,
            "key": d.key,
            "filename": d.filename or "",
            "contentType": d.content_type or "",
            "sizeBytes": int(d.size_bytes or 0),
            "status": d.status,
            "createdAt": d.created_at.isoformat(),
            "updatedAt": d.updated_at.isoformat(),
            "kycStatus": tp.kyc_status,
        })
