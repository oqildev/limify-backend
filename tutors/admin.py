from django.contrib import admin
from .models import TutorResource, TutorProfile, TutorSubjectOffer, TutorQualification, TutorVideoIntro


@admin.register(TutorResource)
class TutorResourceAdmin(admin.ModelAdmin):
    list_display = ("id", "tutor", "title", "type", "size", "is_public", "updated_at")
    list_filter = ("type", "is_public")
    search_fields = ("title", "file_url", "tutor__first_name", "tutor__last_name")
    autocomplete_fields = ("tutor",)


@admin.register(TutorProfile)
class TutorProfileAdmin(admin.ModelAdmin):
    list_display = ("user_id", "first_name", "last_name", "status", "rating", "reviews_count")
    search_fields = ("first_name", "last_name", "headline")


@admin.register(TutorSubjectOffer)
class TutorSubjectOfferAdmin(admin.ModelAdmin):
    list_display = ("id", "tutor", "subject_id", "price_per_hour", "is_active")
    list_filter = ("is_active",)
    search_fields = ("subject_id", "tutor__first_name", "tutor__last_name")


@admin.register(TutorQualification)
class TutorQualificationAdmin(admin.ModelAdmin):
    list_display = ("id", "tutor", "created_at")
    search_fields = ("tutor__first_name", "tutor__last_name")


@admin.register(TutorVideoIntro)
class TutorVideoIntroAdmin(admin.ModelAdmin):
    list_display = ("id", "tutor", "status", "duration_sec")
    list_filter = ("status",)
    search_fields = ("tutor__first_name", "tutor__last_name")
