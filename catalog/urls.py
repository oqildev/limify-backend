from django.urls import path
from rest_framework.routers import DefaultRouter
from .views import (
    SubjectViewSet, 
    TagViewSet, 
    LevelsView, 
    ExamsView, 
    SubjectLevelsView, 
    LevelSchemesView,
    SubjectSearchView,
    SubjectDetailView,
    SubjectCategoriesView,
    SubjectHighlightsView,
)

router = DefaultRouter()
# Note: SubjectViewSet is kept for backward compatibility
# Returns format: {"next": null, "previous": null, "results": [...]}
# Endpoint: GET /v1/subjects/ (list) and GET /v1/subjects/{id}/ (detail)
router.register(r"subjects", SubjectViewSet, basename="subject")
router.register(r"tags", TagViewSet, basename="tag")

# IMPORTANT: These paths must come BEFORE the router URLs to avoid conflicts
# Router creates: GET /v1/subjects/ and GET /v1/subjects/{id}/
# So we put specific paths first, then router URLs
urlpatterns = [
    # New Subjects page API (must come before router)
    # /v1/subjects/highlights - homepage cards (qualified tutors per subject)
    path("subjects/highlights", SubjectHighlightsView.as_view(), name="subject-highlights"),
    # /v1/subjects/search - search and filter subjects (new format with stats)
    path("subjects/search", SubjectSearchView.as_view(), name="subject-search"),
    # /v1/subjects/categories - list of category values for dropdown
    path("subjects/categories", SubjectCategoriesView.as_view(), name="subject-categories"),
    # /v1/subjects/card/<id_or_slug> - get subject card details (new format with stats)
    # Note: Using /card/ to avoid conflict with router's /subjects/{id}/
    path("subjects/card/<str:subject_id_or_slug>", SubjectDetailView.as_view(), name="subject-card"),
    # /v1/subjects/levels
    path("subjects/levels", LevelsView.as_view()),
    # /v1/subjects/exams
    path("subjects/exams", ExamsView.as_view()),
    # /v1/subjects/<slug>/levels
    path("subjects/<slug:slug>/levels", SubjectLevelsView.as_view()),
    # /v1/subjects/schemes
    path("subjects/schemes", LevelSchemesView.as_view()),
] + router.urls
