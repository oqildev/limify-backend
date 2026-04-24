from __future__ import annotations

import os
import uuid as uuid_lib

from django.conf import settings
from django.utils import timezone
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.throttling import ScopedRateThrottle

from core.problem import problem
from core.response import list_response
from core.storage import generate_presigned_s3_put, public_cdn_url_for_key
from dashboard.permissions import IsTutor

from .models import PromoCampaign, PromoCreative, PromoPackage, PromoPayment


def _get_tp(request):
    try:
        return request.user.tutor_profile
    except Exception:
        return None


class MePromoPackagesView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    def get(self, request):
        qs = PromoPackage.objects.filter(is_active=True).order_by("placement", "price_minor_uzs")
        items = [
            {
                "id": str(p.id),
                "key": p.key,
                "name": p.name,
                "placement": p.placement,
                "durationDays": p.duration_days,
                "slots": p.slots,
                "priceMinorUzs": p.price_minor_uzs,
                "currency": p.currency,
            }
            for p in qs
        ]
        return list_response(items=items)


class MePromoCreativesView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    def get(self, request):
        tp = _get_tp(request)
        if not tp:
            return problem(403, "FORBIDDEN", "Tutor profile required")
        qs = PromoCreative.objects.filter(tutor=tp).order_by("-created_at")[:50]
        items = [
            {
                "id": str(c.id),
                "placement": c.placement,
                "titles": c.titles,
                "subtitles": c.subtitles or {},
                "imageUrl": c.image_url,
                "audienceType": c.audience_type,
                "subjectSlug": c.subject_slug,
                "status": c.status,
                "createdAt": c.created_at.isoformat().replace("+00:00", "Z"),
            }
            for c in qs
        ]
        return list_response(items=items)

    def post(self, request):
        tp = _get_tp(request)
        if not tp:
            return problem(403, "FORBIDDEN", "Tutor profile required")

        placement = (request.data.get("placement") or "").strip()
        
        # Multi-language titles: {"uz": "...", "ru": "...", "en": "..."}
        titles = request.data.get("titles")
        subtitles = request.data.get("subtitles") or {}
        
        # Validate titles structure
        if not isinstance(titles, dict):
            return problem(400, "VALIDATION_ERROR", "titles must be an object with uz, ru, en keys")
        
        # At minimum, uz title is required
        title_uz = (titles.get("uz") or "").strip()
        if not title_uz:
            return problem(400, "VALIDATION_ERROR", "titles.uz is required")
        
        # Clean and validate titles
        clean_titles = {}
        for locale in PromoCreative.SUPPORTED_LOCALES:
            val = (titles.get(locale) or "").strip()
            if val:
                if len(val) > 200:
                    return problem(400, "VALIDATION_ERROR", f"titles.{locale} max length is 200")
                clean_titles[locale] = val
        
        # Clean subtitles
        clean_subtitles = {}
        if isinstance(subtitles, dict):
            for locale in PromoCreative.SUPPORTED_LOCALES:
                val = (subtitles.get(locale) or "").strip()
                if val:
                    if len(val) > 240:
                        return problem(400, "VALIDATION_ERROR", f"subtitles.{locale} max length is 240")
                    clean_subtitles[locale] = val
        
        image_url = (request.data.get("imageUrl") or "").strip()
        image_key = (request.data.get("imageKey") or "").strip()
        audience_type = (request.data.get("audienceType") or PromoCreative.AudienceType.GENERAL).strip()
        subject_slug = (request.data.get("subjectSlug") or "").strip()

        # Support both imageUrl (legacy) and imageKey (presigned upload)
        if image_key:
            allowed_prefix = f"promo-images/{request.user.id}/"
            if not image_key.startswith(allowed_prefix):
                return problem(403, "FORBIDDEN", f"imageKey must start with {allowed_prefix}")
            image_url = public_cdn_url_for_key(image_key)

        if not placement or not image_url:
            return problem(400, "VALIDATION_ERROR", "placement and imageUrl or imageKey are required")

        if placement not in dict(PromoCreative.Placement.choices):
            return problem(400, "VALIDATION_ERROR", "invalid placement")

        if audience_type not in dict(PromoCreative.AudienceType.choices):
            audience_type = PromoCreative.AudienceType.GENERAL

        obj = PromoCreative.objects.create(
            placement=placement,
            titles=clean_titles,
            subtitles=clean_subtitles,
            image_url=image_url,
            audience_type=audience_type,
            subject_slug=subject_slug,
            tutor=tp,
            status=PromoCreative.Status.DRAFT,
        )
        return Response({"id": str(obj.id)}, status=201)


class MePromoCreativeImagePresignView(APIView):
    """Generate presigned PUT URL for promo creative image (tutor only)."""

    permission_classes = [IsAuthenticated, IsTutor]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'uploads_presign'

    def post(self, request):
        tp = _get_tp(request)
        if not tp:
            return problem(403, "FORBIDDEN", "Tutor profile required")

        filename = (request.data.get("filename") or "").strip()
        content_type = (request.data.get("contentType") or "").strip()
        content_length = int(request.data.get("contentLength") or 0)

        if not content_type or content_length <= 0:
            return problem(400, "PRESIGN_INVALID", "contentType and contentLength are required")

        if not content_type.startswith("image/"):
            return problem(415, "FILE_TYPE_UNSUPPORTED", f"Unsupported content type: {content_type}")

        # Determine file extension
        ext = ""
        if filename:
            _, ext = os.path.splitext(filename)
            ext = (ext or "").lower()
            if len(ext) > 12:
                ext = ""
        if not ext:
            if content_type == "image/jpeg":
                ext = ".jpg"
            elif content_type == "image/png":
                ext = ".png"
            elif content_type == "image/webp":
                ext = ".webp"
            else:
                ext = ".jpg"

        max_mb = 10
        if content_length > max_mb * 1024 * 1024:
            return problem(413, "FILE_TOO_LARGE", f"Max size is {max_mb} MB")

        # Key format: promo-images/{tutor_user_id}/{uuid}.{ext}
        key = f"promo-images/{request.user.id}/{uuid_lib.uuid4().hex}{ext}"
        sse = getattr(settings, "AWS_SSE", None)
        expires = getattr(settings, 'PRESIGNED_EXPIRES_SEC', 600)
        upload_url = generate_presigned_s3_put(
            key=key,
            content_type=content_type,
            content_length=content_length,
            expires=expires,
            sse='AES256' if (sse and str(sse).upper() in {'SSE-S3', 'AES256'}) else None,
        )
        if not upload_url:
            return problem(500, "PRESIGN_FAILED", "Failed to generate presigned URL")

        return Response({
            "uploadUrl": upload_url,
            "key": key,
            "publicUrl": public_cdn_url_for_key(key),
            "expiresIn": expires,
        })


class MePromoCreativeDetailView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    def patch(self, request, id):
        tp = _get_tp(request)
        if not tp:
            return problem(403, "FORBIDDEN", "Tutor profile required")
        obj = get_object_or_404(PromoCreative, id=id, tutor=tp)

        # Creative moderation flow:
        # - Tutors can edit draft/rejected creatives.
        # - Pending/active creatives are locked (must be handled by admin).
        if obj.status in {PromoCreative.Status.PENDING, PromoCreative.Status.ACTIVE}:
            return problem(409, "INVALID_STATE", "creative cannot be edited while pending/active")

        updates = {}
        update_fields = []
        
        # Handle multi-language titles
        if "titles" in request.data:
            titles = request.data.get("titles")
            if not isinstance(titles, dict):
                return problem(400, "VALIDATION_ERROR", "titles must be an object")
            # Merge with existing titles
            new_titles = dict(obj.titles) if obj.titles else {}
            for locale in PromoCreative.SUPPORTED_LOCALES:
                if locale in titles:
                    val = (titles.get(locale) or "").strip()
                    if val:
                        if len(val) > 200:
                            return problem(400, "VALIDATION_ERROR", f"titles.{locale} max length is 200")
                        new_titles[locale] = val
            if not new_titles.get("uz"):
                return problem(400, "VALIDATION_ERROR", "titles.uz is required")
            obj.titles = new_titles
            update_fields.append("titles")
        
        # Handle multi-language subtitles
        if "subtitles" in request.data:
            subtitles = request.data.get("subtitles")
            if subtitles and not isinstance(subtitles, dict):
                return problem(400, "VALIDATION_ERROR", "subtitles must be an object")
            new_subtitles = dict(obj.subtitles) if obj.subtitles else {}
            if isinstance(subtitles, dict):
                for locale in PromoCreative.SUPPORTED_LOCALES:
                    if locale in subtitles:
                        val = (subtitles.get(locale) or "").strip()
                        if val:
                            if len(val) > 240:
                                return problem(400, "VALIDATION_ERROR", f"subtitles.{locale} max length is 240")
                            new_subtitles[locale] = val
                        else:
                            new_subtitles.pop(locale, None)
            obj.subtitles = new_subtitles
            update_fields.append("subtitles")
        
        # Handle other fields
        for field_key, model_field in [
            ("imageUrl", "image_url"),
            ("audienceType", "audience_type"),
            ("subjectSlug", "subject_slug"),
        ]:
            if field_key in request.data:
                updates[model_field] = (request.data.get(field_key) or "").strip()

        # Support imageKey (presigned upload) - converts to image_url
        if "imageKey" in request.data:
            image_key = (request.data.get("imageKey") or "").strip()
            if image_key:
                allowed_prefix = f"promo-images/{request.user.id}/"
                if not image_key.startswith(allowed_prefix):
                    return problem(403, "FORBIDDEN", f"imageKey must start with {allowed_prefix}")
                updates["image_url"] = public_cdn_url_for_key(image_key)

        if "audience_type" in updates and updates["audience_type"] not in dict(PromoCreative.AudienceType.choices):
            updates["audience_type"] = PromoCreative.AudienceType.GENERAL

        if updates:
            for k, v in updates.items():
                setattr(obj, k, v)
                update_fields.append(k)
        
        if update_fields:
            obj.save(update_fields=update_fields + ["updated_at"])

        return Response({"ok": True})


class MePromoCreativeSubmitView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    def post(self, request, id):
        tp = _get_tp(request)
        if not tp:
            return problem(403, "FORBIDDEN", "Tutor profile required")
        obj = get_object_or_404(PromoCreative, id=id, tutor=tp)

        if obj.status == PromoCreative.Status.ACTIVE:
            return Response({"ok": True, "already": True})
        if obj.status == PromoCreative.Status.PENDING:
            return Response({"ok": True, "pending": True})

        # Allow submit from draft or rejected.
        obj.status = PromoCreative.Status.PENDING
        obj.save(update_fields=["status", "updated_at"])
        return Response({"ok": True, "status": obj.status})


class MePromoCampaignsView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    def get(self, request):
        tp = _get_tp(request)
        if not tp:
            return problem(403, "FORBIDDEN", "Tutor profile required")
        locale = (request.GET.get("locale") or "uz").strip().lower()
        if locale not in PromoCreative.SUPPORTED_LOCALES:
            locale = "uz"
        qs = PromoCampaign.objects.filter(owner_tutor=tp).select_related("creative", "package").order_by("-created_at")[:50]
        items = []
        for c in qs:
            items.append(
                {
                    "id": str(c.id),
                    "creativeId": str(c.creative_id),
                    "creativeName": c.creative.get_title(locale),
                    "creativeTitles": c.creative.titles,
                    "creativeImageUrl": c.creative.image_url,
                    "packageId": str(c.package_id) if c.package_id else None,
                    "packageName": c.package.name if c.package_id else None,
                    "startsAt": c.starts_at.isoformat().replace("+00:00", "Z"),
                    "endsAt": c.ends_at.isoformat().replace("+00:00", "Z"),
                    "priority": c.priority,
                    "status": c.status,
                    "paymentStatus": c.payment_status,
                    "amountMinorUzs": c.amount_minor_uzs,
                    "currency": c.currency,
                }
            )
        return list_response(items=items)

    def post(self, request):
        tp = _get_tp(request)
        if not tp:
            return problem(403, "FORBIDDEN", "Tutor profile required")

        creative_id = request.data.get("creativeId")
        package_id = request.data.get("packageId")
        if not creative_id or not package_id:
            return problem(400, "VALIDATION_ERROR", "creativeId and packageId are required")

        creative = get_object_or_404(PromoCreative, id=creative_id, tutor=tp)
        package = get_object_or_404(PromoPackage, id=package_id, is_active=True)

        if creative.placement != package.placement:
            return problem(400, "VALIDATION_ERROR", "package placement mismatch")

        now = timezone.now()
        starts_at = now
        ends_at = now + timezone.timedelta(days=int(package.duration_days))

        camp = PromoCampaign.objects.create(
            creative=creative,
            package=package,
            owner_tutor=tp,
            starts_at=starts_at,
            ends_at=ends_at,
            priority=50,
            status=PromoCampaign.Status.PAUSED,
            payment_status=PromoCampaign.PaymentStatus.UNPAID,
            amount_minor_uzs=package.price_minor_uzs,
            currency=package.currency,
        )

        return Response({"id": str(camp.id)}, status=201)


class MePromoCampaignCheckoutView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    def post(self, request, id):
        tp = _get_tp(request)
        if not tp:
            return problem(403, "FORBIDDEN", "Tutor profile required")

        camp = get_object_or_404(PromoCampaign, id=id, owner_tutor=tp)
        if camp.payment_status != PromoCampaign.PaymentStatus.UNPAID:
            return problem(409, "INVALID_STATE", "campaign is already paid")

        pay = PromoPayment.objects.create(
            campaign=camp,
            tutor=tp,
            amount_minor_uzs=camp.amount_minor_uzs,
            currency=camp.currency,
            status=PromoPayment.Status.INTENT_CREATED,
            provider="freedompay",
        )

        # Minimal FreedomPay hook: return a redirectUrl built from env.
        from django.conf import settings

        base = getattr(settings, "FREEDOMPAY_CHECKOUT_BASE_URL", "").strip()
        if not base:
            return problem(500, "FREEDOMPAY_NOT_CONFIGURED", "FREEDOMPAY_CHECKOUT_BASE_URL is not set")

        redirect_url = f"{base.rstrip('/')}/{pay.id}"
        return Response({"paymentId": str(pay.id), "redirectUrl": redirect_url})
