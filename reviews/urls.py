from django.urls import path

from .views import ReviewReplyCreateView, ReviewSubmitView, ReviewUpdateView

urlpatterns = [
    path("", ReviewSubmitView.as_view()),
    path("<uuid:review_id>/", ReviewUpdateView.as_view()),
    path("<uuid:review_id>/reply/", ReviewReplyCreateView.as_view()),
]
