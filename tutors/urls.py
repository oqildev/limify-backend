from django.urls import path
from .views import (
    TutorProfileBasicView,
    TutorQualificationView,
    TutorProfileScreenView,
    TutorProfileMeView,
    TutorMyStudentsView,
    TutorAvatarUpdateView,
    TutorVideoIntroView,
    TutorTeachingTagsView,
    TutorPublicSearchView,
    TutorPublicDetailView,
    TutorReviewsSummaryView,
    TutorReviewsListView,
    TutorResourcesView,
)
from .views_reviews import TutorMeRatingsSummaryView, TutorMeReviewsListView
from .views_kyc import KycDocumentPresignView, KycDocumentDownloadPresignView, KycDocumentsView

urlpatterns = [
    # Public listing
    path("", TutorPublicSearchView.as_view()),  # /v1/tutors
    path("<int:tutor_id>", TutorPublicDetailView.as_view()),
    path("<int:tutor_id>/reviews/summary", TutorReviewsSummaryView.as_view()),
    path("<int:tutor_id>/reviews", TutorReviewsListView.as_view()),
    path("<int:tutor_id>/resources", TutorResourcesView.as_view()),
    path("onboarding/profile-basic", TutorProfileBasicView.as_view()),
    path("onboarding/qualification", TutorQualificationView.as_view()),
    # Profile page (me)
    path("me/profile-screen", TutorProfileScreenView.as_view()),
    path("me", TutorProfileMeView.as_view()),
    path("me/students", TutorMyStudentsView.as_view()),
    path("me/avatar", TutorAvatarUpdateView.as_view()),
    path("me/video-intro", TutorVideoIntroView.as_view()),
    path("me/teaching-tags", TutorTeachingTagsView.as_view()),
    # Tutor dashboard: Reviews & Ratings
    path("me/reviews/", TutorMeReviewsListView.as_view()),
    path("me/ratings/summary/", TutorMeRatingsSummaryView.as_view()),
    # KYC
    path("kyc/presign", KycDocumentPresignView.as_view()),
    path("kyc/presign-download", KycDocumentDownloadPresignView.as_view()),
    path("kyc", KycDocumentsView.as_view()),
]
