from django.contrib import admin
from .models import SmsLog, Notification

@admin.register(SmsLog)
class SmsLogAdmin(admin.ModelAdmin):
    list_display = ("id", "provider", "to_number", "status", "response_code", "retries", "created_at")
    list_filter = ("provider", "status", "created_at")
    search_fields = ("to_number", "provider_message_id", "response_body", "error_message")
    readonly_fields = ("id", "created_at", "sent_at")
    ordering = ("-created_at",)


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "type", "channel", "status", "read_at", "created_at")
    list_filter = ("channel", "status", "type", "created_at")
    search_fields = ("user__phone", "type", "title_key", "body_key")
    readonly_fields = ("id", "created_at", "sent_at", "read_at")
    ordering = ("-created_at",)
