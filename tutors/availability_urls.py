from django.urls import path
from .availability_views import (
    MeAvailabilityTemplateView, MeAvailabilityExceptionsView,
    MeAvailabilitySlotsView, PublicTutorAvailabilityView,
    MeQuickSettingsView, TutorStatsView, SchedulePerformanceView,
    MeTimeOffView, MeTimeOffDetailView,
)

urlpatterns = [
    path("me/availability/template", MeAvailabilityTemplateView.as_view()),
    path("me/availability/exceptions", MeAvailabilityExceptionsView.as_view()),
    path("me/availability/slots", MeAvailabilitySlotsView.as_view()),
    path("me/quick-settings", MeQuickSettingsView.as_view()),
    path("me/stats", TutorStatsView.as_view()),
    path("me/schedule-performance", SchedulePerformanceView.as_view()),
    path("me/time-off", MeTimeOffView.as_view()),
    path("me/time-off/<int:id>", MeTimeOffDetailView.as_view()),
    path("<int:tutor_id>/availability", PublicTutorAvailabilityView.as_view()),
]
