# authapp/urls.py
from django.urls import path
from .views import SignupStartView, SignupVerifyView, SignupResendView, LoginView, TokenRefreshCamelView, LogoutView, MeView

urlpatterns = [
    path("signup/start", SignupStartView.as_view()),
    path("signup/resend", SignupResendView.as_view()),
    path("signup/verify", SignupVerifyView.as_view()),
    path("login", LoginView.as_view()),
    path("me", MeView.as_view()),
    path("token/refresh", TokenRefreshCamelView.as_view()),
    path("token/logout", LogoutView.as_view()),
]
