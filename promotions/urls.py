from django.urls import path

from .views import PromotionsListView
from .payments_views import freedompay_promotions_webhook

urlpatterns = [
    path("promotions", PromotionsListView.as_view()),
    path("payments/freedompay/webhook", freedompay_promotions_webhook),
]
