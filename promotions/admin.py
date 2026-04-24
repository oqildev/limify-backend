from django.contrib import admin

from .models import PromoCreative, PromoCampaign


@admin.register(PromoCreative)
class PromoCreativeAdmin(admin.ModelAdmin):
    list_display = ("id", "placement", "get_title_uz", "tutor", "status", "updated_at")
    list_filter = ("placement", "status", "audience_type")
    search_fields = ("titles", "tutor__first_name", "tutor__last_name", "tutor__user_id")

    @admin.display(description="Title (UZ)")
    def get_title_uz(self, obj):
        return obj.get_title("uz")


@admin.register(PromoCampaign)
class PromoCampaignAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "creative",
        "owner_tutor",
        "starts_at",
        "ends_at",
        "priority",
        "status",
        "payment_status",
    )
    list_filter = ("status", "payment_status")
    search_fields = ("id", "owner_tutor__user_id")
