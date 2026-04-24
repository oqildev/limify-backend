from __future__ import annotations

from django.db import IntegrityError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from authapp.models import AuditLog
from core.problem import problem
from core.response import list_response

from .models import PromoCampaign, PromoCreative, PromoPackage


def _parse_bool(value, *, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        v = value.strip().lower()
        if v in {"true", "1", "yes", "y", "on"}:
            return True
        if v in {"false", "0", "no", "n", "off"}:
            return False
    return default


def _maybe_activate_campaign(camp: PromoCampaign) -> None:
    """Activate campaign only if paid and creative is approved (active)."""
    now = timezone.now()
    should_be_active = (
        camp.payment_status == PromoCampaign.PaymentStatus.PAID
        and camp.creative.status == PromoCreative.Status.ACTIVE
        and camp.starts_at <= now < camp.ends_at
    )
    desired_status = PromoCampaign.Status.ACTIVE if should_be_active else PromoCampaign.Status.PAUSED
    if camp.status != desired_status:
        camp.status = desired_status
        camp.save(update_fields=["status", "updated_at"])


class AdminPromoPackageListCreateView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        qs = PromoPackage.objects.all().order_by("placement", "price_minor_uzs")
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
                "isActive": p.is_active,
            }
            for p in qs
        ]
        return list_response(items=items)

    @transaction.atomic
    def post(self, request):
        key = (request.data.get("key") or "").strip()
        name = (request.data.get("name") or "").strip()
        placement = (request.data.get("placement") or "").strip()
        if not key or not name or not placement:
            return problem(400, "VALIDATION_ERROR", "key, name, placement are required")

        # Avoid 500s on duplicates; unique constraint exists on PromoPackage.key.
        if PromoPackage.objects.filter(key=key).exists():
            return problem(409, "PROMO_PACKAGE_KEY_TAKEN", request=request)

        try:
            duration_days = int(request.data.get("durationDays", 30))
            slots = int(request.data.get("slots", 1))
            price = int(request.data.get("priceMinorUzs", 0))
        except Exception:
            return problem(400, "VALIDATION_ERROR", "invalid numeric fields")

        currency = (request.data.get("currency") or "UZS").strip() or "UZS"
        is_active = _parse_bool(request.data.get("isActive"), default=True)

        try:
            obj = PromoPackage.objects.create(
                key=key,
                name=name,
                placement=placement,
                duration_days=max(1, min(365, duration_days)),
                slots=max(1, min(10, slots)),
                price_minor_uzs=max(0, price),
                currency=currency,
                is_active=is_active,
            )
        except IntegrityError:
            # Race-condition safe duplicate handling.
            if PromoPackage.objects.filter(key=key).exists():
                return problem(409, "PROMO_PACKAGE_KEY_TAKEN", request=request)
            raise
        AuditLog.write("admin.promo_package.create", user=request.user, entity="promo_package", entity_id=str(obj.id))
        return Response({"id": str(obj.id)}, status=201)


class AdminPromoPackageDetailView(APIView):
    permission_classes = [IsAdminUser]

    @transaction.atomic
    def patch(self, request, id):
        obj = get_object_or_404(PromoPackage, id=id)
        updates = {}
        for key, field in [
            ("name", "name"),
            ("placement", "placement"),
            ("currency", "currency"),
        ]:
            if key in request.data:
                updates[field] = (request.data.get(key) or "").strip()
        for key, field in [
            ("durationDays", "duration_days"),
            ("slots", "slots"),
            ("priceMinorUzs", "price_minor_uzs"),
        ]:
            if key in request.data:
                try:
                    updates[field] = int(request.data.get(key))
                except Exception:
                    return problem(400, "VALIDATION_ERROR", f"invalid {key}")
        if "isActive" in request.data:
            updates["is_active"] = _parse_bool(request.data.get("isActive"), default=obj.is_active)

        if updates:
            for k, v in updates.items():
                setattr(obj, k, v)
            obj.save(update_fields=list(updates.keys()) + ["updated_at"])
        AuditLog.write("admin.promo_package.update", user=request.user, entity="promo_package", entity_id=str(obj.id), meta=updates)
        return Response({"ok": True})


class AdminPromoCampaignListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        qs = PromoCampaign.objects.select_related("creative", "owner_tutor", "package").order_by("-created_at")[:200]
        items = []
        for c in qs:
            items.append(
                {
                    "id": str(c.id),
                    "creativeId": str(c.creative_id),
                    "ownerTutorId": c.owner_tutor.user_id,
                    "packageId": str(c.package_id) if c.package_id else None,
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


class AdminPromoCampaignDetailView(APIView):
    permission_classes = [IsAdminUser]

    @transaction.atomic
    def patch(self, request, id):
        obj = get_object_or_404(PromoCampaign, id=id)
        updates = {}
        if "status" in request.data:
            status_val = (request.data.get("status") or "").strip()
            if status_val not in dict(PromoCampaign.Status.choices):
                return problem(400, "VALIDATION_ERROR", "invalid status")
            updates["status"] = status_val
        if "priority" in request.data:
            try:
                updates["priority"] = int(request.data.get("priority"))
            except Exception:
                return problem(400, "VALIDATION_ERROR", "invalid priority")

        if updates:
            for k, v in updates.items():
                setattr(obj, k, v)
            obj.save(update_fields=list(updates.keys()) + ["updated_at"])
        AuditLog.write("admin.promo_campaign.update", user=request.user, entity="promo_campaign", entity_id=str(obj.id), meta=updates)
        return Response({"ok": True})


class AdminPromoCampaignMarkPaidView(APIView):
    permission_classes = [IsAdminUser]

    @transaction.atomic
    def post(self, request, id):
        obj = get_object_or_404(PromoCampaign, id=id)
        already = obj.payment_status == PromoCampaign.PaymentStatus.PAID
        if not already:
            obj.payment_status = PromoCampaign.PaymentStatus.PAID
            if obj.starts_at > timezone.now():
                obj.starts_at = timezone.now()
            obj.save(update_fields=["payment_status", "starts_at", "updated_at"])

        # Moderation-required: do NOT auto-approve creative.
        # Campaign becomes active only if creative is approved.
        _maybe_activate_campaign(obj)
        AuditLog.write("admin.promo_campaign.mark_paid", user=request.user, entity="promo_campaign", entity_id=str(obj.id))
        return Response({"ok": True, **({"already": True} if already else {})})


class AdminPromoCreativeListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        locale = (request.query_params.get("locale") or "uz").strip().lower()
        if locale not in PromoCreative.SUPPORTED_LOCALES:
            locale = "uz"

        qs = PromoCreative.objects.select_related("tutor", "tutor__user").order_by("-created_at")[:200]
        items = []
        for c in qs:
            items.append(
                {
                    "id": str(c.id),
                    "tutorId": c.tutor.user_id,
                    "placement": c.placement,
                    # Backward-compatible fields (single-locale):
                    "locale": locale,
                    "title": c.get_title(locale),
                    "subtitle": c.get_subtitle(locale),
                    # Preferred fields (multi-locale):
                    "titles": c.titles,
                    "subtitles": c.subtitles or {},
                    "imageUrl": c.image_url,
                    "audienceType": c.audience_type,
                    "subjectSlug": c.subject_slug,
                    "status": c.status,
                    "createdAt": c.created_at.isoformat().replace("+00:00", "Z"),
                }
            )
        return list_response(items=items)


class AdminPromoCreativeDetailView(APIView):
    permission_classes = [IsAdminUser]

    @transaction.atomic
    def patch(self, request, id):
        obj = get_object_or_404(PromoCreative, id=id)
        if "status" not in request.data:
            return problem(400, "VALIDATION_ERROR", "status is required")

        status_val = (request.data.get("status") or "").strip()
        if status_val not in dict(PromoCreative.Status.choices):
            return problem(400, "VALIDATION_ERROR", "invalid status")

        obj.status = status_val
        obj.save(update_fields=["status", "updated_at"])

        # If approved, auto-activate any paid campaigns that are in-window.
        if obj.status == PromoCreative.Status.ACTIVE:
            camps = (
                PromoCampaign.objects.select_for_update()
                .filter(creative=obj)
                .select_related("creative")
            )
            for camp in camps:
                _maybe_activate_campaign(camp)

        AuditLog.write(
            "admin.promo_creative.update",
            user=request.user,
            entity="promo_creative",
            entity_id=str(obj.id),
            meta={"status": obj.status},
        )
        return Response({"ok": True})
