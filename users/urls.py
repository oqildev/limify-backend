from django.urls import path
from authapp.views import DeviceListView, DeviceDetailView

urlpatterns = [
    path("devices", DeviceListView.as_view()),
    path("devices/<int:pk>", DeviceDetailView.as_view()),
]
