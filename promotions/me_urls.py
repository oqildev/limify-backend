from django.urls import path

from .me_views import (
    MePromoPackagesView,
    MePromoCreativesView,
    MePromoCreativeImagePresignView,
    MePromoCreativeDetailView,
    MePromoCreativeSubmitView,
    MePromoCampaignsView,
    MePromoCampaignCheckoutView,
)

urlpatterns = [
    path("promotions/packages", MePromoPackagesView.as_view()),
    path("promotions/creatives", MePromoCreativesView.as_view()),
    path("promotions/creatives/image/presign", MePromoCreativeImagePresignView.as_view()),
    path("promotions/creatives/<uuid:id>", MePromoCreativeDetailView.as_view()),
    path("promotions/creatives/<uuid:id>/submit", MePromoCreativeSubmitView.as_view()),
    path("promotions/campaigns", MePromoCampaignsView.as_view()),
    path("promotions/campaigns/<uuid:id>/checkout", MePromoCampaignCheckoutView.as_view()),
]
