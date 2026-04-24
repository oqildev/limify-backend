from django.urls import path
from .admin_views import AdminFeeListCreateView, AdminFeeDetailView

urlpatterns = [
    path("fees", AdminFeeListCreateView.as_view()),
    path("fees/<int:id>", AdminFeeDetailView.as_view()),
]
