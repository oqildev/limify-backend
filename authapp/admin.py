# authapp/admin.py
from django.contrib import admin
from .models import SignupSession

@admin.register(SignupSession)
class SignupSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "role", "phone", "email", "is_verified", "created_at")
    search_fields = ("phone", "email")
    list_filter = ("role", "is_verified")
    readonly_fields = ("created_at", "otp_expires_at", "resend_at", "attempts")
