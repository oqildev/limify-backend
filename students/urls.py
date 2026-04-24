# students/urls.py
from django.urls import path
from .views import (
    StudentLearningProfileView,
    StudentMeView,
    StudentAvatarUpdateView,
    StudentActivitiesListView,
    StudentSessionsView,
)
from .views_reviews import StudentMeReviewsView
from .views_reviews_dashboard import (
    StudentMePendingReviewsView,
    StudentMePendingReviewTeachersView,
    StudentMeReviewsAchievementsView,
    StudentMeReviewsExportView,
    StudentMeReviewsRatingDistributionView,
    StudentMeReviewsRecentActivityView,
    StudentMeReviewsSummaryView,
)

urlpatterns = [
    path("onboarding/profile", StudentLearningProfileView.as_view()),
    path("me", StudentMeView.as_view()),
    path("me/avatar", StudentAvatarUpdateView.as_view()),
    path("me/activities", StudentActivitiesListView.as_view()),
    path("me/sessions", StudentSessionsView.as_view()),
    path("me/reviews", StudentMeReviewsView.as_view()),
    path("me/reviews/", StudentMeReviewsView.as_view()),

    # Reviews & Ratings dashboard blocks
    path("me/reviews/summary", StudentMeReviewsSummaryView.as_view()),
    path("me/reviews/rating-distribution", StudentMeReviewsRatingDistributionView.as_view()),
    path("me/reviews/achievements", StudentMeReviewsAchievementsView.as_view()),
    path("me/reviews/recent", StudentMeReviewsRecentActivityView.as_view()),
    path("me/reviews/pending", StudentMePendingReviewsView.as_view()),
    path("me/reviews/pending-teachers", StudentMePendingReviewTeachersView.as_view()),
    path("me/reviews/export", StudentMeReviewsExportView.as_view()),
]
