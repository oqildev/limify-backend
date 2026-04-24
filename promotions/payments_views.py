from __future__ import annotations

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core.problem import problem

from .models import PromoCampaign, PromoCreative, PromoPayment


def _maybe_activate_campaign(camp: PromoCampaign) -> None:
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


@api_view(["POST"])
@permission_classes([AllowAny])
def freedompay_promotions_webhook(request):
    """Minimal webhook handler for FreedomPay callbacks.

    Expected payload (MVP):
      { paymentId: <uuid>, success: true|false, providerRef?: str }

    This keeps the contract simple until FreedomPay's exact webhook format is wired in.
    """
    payload = request.data or {}
    pid = payload.get("paymentId")
    if not pid:
        return problem(400, "VALIDATION_ERROR", "missing paymentId")

    success = bool(payload.get("success"))
    provider_ref = payload.get("providerRef")

    with transaction.atomic():
        pay = get_object_or_404(PromoPayment.objects.select_for_update(), id=pid)
        # Idempotent
        if pay.status in {PromoPayment.Status.PAID, PromoPayment.Status.FAILED}:
            if pay.status == PromoPayment.Status.PAID:
                camp = PromoCampaign.objects.select_for_update().select_related("creative").get(id=pay.campaign_id)
                if camp.payment_status != PromoCampaign.PaymentStatus.PAID:
                    camp.payment_status = PromoCampaign.PaymentStatus.PAID
                    camp.save(update_fields=["payment_status", "updated_at"])
                _maybe_activate_campaign(camp)
                return Response({"ok": True, "status": pay.status, "campaignId": str(camp.id)})

            return Response({"ok": True, "status": pay.status})

        if success:
            pay.status = PromoPayment.Status.PAID
            if provider_ref:
                pay.provider_ref = str(provider_ref)
            pay.updated_at = timezone.now()
            pay.save(update_fields=["status", "provider_ref", "updated_at"])

            camp = PromoCampaign.objects.select_for_update().select_related("creative").get(id=pay.campaign_id)
            camp.payment_status = PromoCampaign.PaymentStatus.PAID
            if camp.starts_at > timezone.now():
                camp.starts_at = timezone.now()
            camp.save(update_fields=["payment_status", "starts_at", "updated_at"])

            # Moderation-required: do NOT auto-approve creative.
            _maybe_activate_campaign(camp)
            return Response({"ok": True, "status": "paid", "campaignId": str(camp.id)})

        pay.status = PromoPayment.Status.FAILED
        pay.updated_at = timezone.now()
        pay.save(update_fields=["status", "updated_at"])
        return Response({"ok": True, "status": "failed"})
