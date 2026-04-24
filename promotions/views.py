from __future__ import annotations

from django.core.cache import cache
from django.utils import timezone
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.problem import problem

from .models import PromoCampaign
from .serializers import PromotionCarouselItemSerializer


class PromotionsListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        placement = (request.GET.get("placement") or "homepage_carousel").strip()

        try:
            limit = int(request.GET.get("limit", "6"))
        except Exception:
            limit = 6
        limit = max(1, min(20, limit))

        cache_key = f"promotions:{placement}:{limit}"
        cached = cache.get(cache_key)
        if cached:
            return Response(cached)

        now = timezone.now()
        qs = (
            PromoCampaign.objects.filter(
                status=PromoCampaign.Status.ACTIVE,
                payment_status=PromoCampaign.PaymentStatus.PAID,
                starts_at__lte=now,
                ends_at__gt=now,
                creative__placement=placement,
                creative__status="active",
            )
            .select_related("creative", "creative__tutor")
            .order_by("-priority", "-starts_at")
        )

        items = [PromotionCarouselItemSerializer.from_campaign(c) for c in qs[:limit]]
        out = {"items": items}
        cache.set(cache_key, out, timeout=30)
        return Response(out)
