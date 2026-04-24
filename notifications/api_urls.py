from django.urls import path

from .views import (
    MeNotificationsListView,
    MeNotificationsReadAllView,
    MeNotificationsReadView,
    MeNotificationsUnreadCountView,
)

urlpatterns = [
    path("me/notifications", MeNotificationsListView.as_view()),
    path("me/notifications/unread-count", MeNotificationsUnreadCountView.as_view()),
    path("me/notifications/read", MeNotificationsReadView.as_view()),
    path("me/notifications/read-all", MeNotificationsReadAllView.as_view()),
]
