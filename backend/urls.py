from django.contrib import admin
from django.urls import path, include
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from core.views import healthz, OnboardingStatusView, OnboardingStepsView, UploadPresignView

urlpatterns = [
    path("admin/", admin.site.urls),
		# OpenAPI schema & Swagger
    path("v1/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("v1/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("v1/redoc/", SpectacularRedocView.as_view(url_name="schema")),
    # Auth API
    path("v1/auth/", include("authapp.urls")),
		path("healthz", healthz),
    path("v1/healthz", healthz),  
	  path("v1/integrations/", include("notifications.urls")),
    path("v1/", include("notifications.api_urls")),
		path("v1/", include("catalog.urls")),
  path("v1/admin/", include("tutors.admin_urls")),
  path("v1/admin/", include("payments.admin_urls")),
  path("v1/admin/", include("promotions.admin_urls")),
  path("v1/admin/", include("users.admin_urls")),
    path("v1/tutors/", include("tutors.availability_urls")),
    path("v1/tutors/", include("tutors.urls")),  # onboarding basic/qualification/submit
    path("v1/students/", include("students.urls")),  # student learning profile & complete
  path("v1/me/", include("users.urls")),  # devices
  path("v1/me/", include("promotions.me_urls")),
    path("v1/", include("dashboard.urls")),
  path("v1/", include("payments.urls")),
  path("v1/", include("promotions.urls")),
    path("v1/onboarding/status", OnboardingStatusView.as_view()),
    path("v1/onboarding/steps", OnboardingStepsView.as_view()),
  path("v1/uploads/presign", UploadPresignView.as_view()),
  path("v1/", include("messaging.urls")),
  path("v1/reviews/", include("reviews.urls")),
    path("v1/", include("courses.urls")),  # Group courses
    path("v1/", include("promotions.urls")),
]
