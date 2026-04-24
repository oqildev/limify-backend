from django.urls import path
from .views import StudentDashboardView, TutorDashboardView

urlpatterns = [
    path("student/dashboard", StudentDashboardView.as_view()),
    path("tutor/dashboard", TutorDashboardView.as_view()),
]
