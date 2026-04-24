"""Payment URLs module.

NOTE: Old booking payment routes removed.
Subscription payment routes are in courses/urls.py.
"""
from django.urls import path

urlpatterns = [
    # Old booking payment endpoints removed:
    # - /payments/webhook
    # - /payments/intent
    # - /payments/<uuid:id>
]
