from django.urls import path

from .admin_views import AdminUserListView, AdminUserDetailView

urlpatterns = [
    path("users", AdminUserListView.as_view()),
    path("users/<int:id>", AdminUserDetailView.as_view()),
]
