from django.urls import path
from .admin_views import (
    AdminTutorReviewListView, AdminTutorApproveView, AdminTutorRejectView
)

urlpatterns = [
    path("tutors/reviews", AdminTutorReviewListView.as_view()),
    path("tutors/<int:tutor_id>/approve", AdminTutorApproveView.as_view()),
    path("tutors/<int:tutor_id>/reject", AdminTutorRejectView.as_view()),
]
