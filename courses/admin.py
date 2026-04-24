from django.contrib import admin
from django.utils.html import format_html

from .models import (
    GroupCourse,
    CourseSchedule,
    CourseSession,
    CourseSubscription,
    SessionParticipant,
    SubscriptionPayment,
    GroupClassroom,
)


class CourseScheduleInline(admin.TabularInline):
    model = CourseSchedule
    extra = 1


@admin.register(GroupCourse)
class GroupCourseAdmin(admin.ModelAdmin):
    list_display = [
        "title",
        "tutor",
        "subject",
        "status",
        "duration_months",
        "monthly_price_display",
        "students_display",
        "start_date",
    ]
    list_filter = ["status", "duration_months", "subject"]
    search_fields = ["title", "tutor__user__first_name", "tutor__user__last_name"]
    readonly_fields = ["id", "created_at", "updated_at"]
    inlines = [CourseScheduleInline]

    def monthly_price_display(self, obj):
        return f"{obj.monthly_price_uzs:,} UZS"
    monthly_price_display.short_description = "Monthly Price"

    def students_display(self, obj):
        return f"{obj.active_students_count}/{obj.max_students}"
    students_display.short_description = "Students"


@admin.register(CourseSession)
class CourseSessionAdmin(admin.ModelAdmin):
    list_display = [
        "session_number",
        "course",
        "start_at",
        "status",
        "attendance_display",
    ]
    list_filter = ["status", "course"]
    search_fields = ["course__title", "room_uuid"]
    readonly_fields = ["id", "created_at", "updated_at"]

    def attendance_display(self, obj):
        return obj.attendance_count
    attendance_display.short_description = "Attended"


@admin.register(CourseSubscription)
class CourseSubscriptionAdmin(admin.ModelAdmin):
    list_display = [
        "student",
        "course",
        "status",
        "start_date",
        "end_date",
        "monthly_price_display",
    ]
    list_filter = ["status", "course"]
    search_fields = ["student__first_name", "student__last_name", "course__title"]
    readonly_fields = ["id", "created_at", "updated_at"]

    def monthly_price_display(self, obj):
        return f"{obj.monthly_price_uzs:,} UZS"
    monthly_price_display.short_description = "Monthly Price"


@admin.register(SubscriptionPayment)
class SubscriptionPaymentAdmin(admin.ModelAdmin):
    list_display = [
        "subscription",
        "billing_month",
        "amount_display",
        "status",
        "due_date",
        "paid_at",
    ]
    list_filter = ["status", "provider"]
    search_fields = ["subscription__student__first_name", "provider_ref"]
    readonly_fields = ["id", "created_at", "updated_at"]

    def amount_display(self, obj):
        return f"{obj.amount_uzs:,} UZS"
    amount_display.short_description = "Amount"


@admin.register(SessionParticipant)
class SessionParticipantAdmin(admin.ModelAdmin):
    list_display = [
        "session",
        "subscription",
        "status",
        "duration_display",
    ]
    list_filter = ["status"]
    readonly_fields = ["created_at", "updated_at"]

    def duration_display(self, obj):
        minutes = obj.total_duration_seconds // 60
        return f"{minutes} min"
    duration_display.short_description = "Duration"


@admin.register(GroupClassroom)
class GroupClassroomAdmin(admin.ModelAdmin):
    list_display = ["room_uuid", "session", "status"]
    list_filter = ["status"]
    search_fields = ["room_uuid"]
    readonly_fields = ["created_at", "updated_at"]
