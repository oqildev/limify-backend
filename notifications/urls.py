from django.urls import path
from .views import SmsHealthView

urlpatterns = [ path("health/sms/", SmsHealthView.as_view()) ]
