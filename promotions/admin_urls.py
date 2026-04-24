from django.urls import path

from .admin_views import (
    AdminPromoPackageListCreateView,
    AdminPromoPackageDetailView,
    AdminPromoCreativeListView,
    AdminPromoCreativeDetailView,
    AdminPromoCampaignListView,
    AdminPromoCampaignDetailView,
    AdminPromoCampaignMarkPaidView,
)

urlpatterns = [
    path("promotions/packages", AdminPromoPackageListCreateView.as_view()),
    path("promotions/packages/<uuid:id>", AdminPromoPackageDetailView.as_view()),
    path("promotions/creatives", AdminPromoCreativeListView.as_view()),
    path("promotions/creatives/<uuid:id>", AdminPromoCreativeDetailView.as_view()),
    path("promotions/campaigns", AdminPromoCampaignListView.as_view()),
    path("promotions/campaigns/<uuid:id>", AdminPromoCampaignDetailView.as_view()),
    path("promotions/campaigns/<uuid:id>/mark-paid", AdminPromoCampaignMarkPaidView.as_view()),
]
