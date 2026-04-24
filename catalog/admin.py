from django.contrib import admin

from .models import Level, Subject, Tag


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
	list_display = ("name", "slug", "category", "is_featured", "is_trending", "level_scheme")
	list_filter = ("category", "is_featured", "is_trending", "level_scheme")
	search_fields = ("name", "slug", "description")
	ordering = ("name",)
	prepopulated_fields = {"slug": ("name",)}
	fields = (
		"name",
		"slug",
		"description",
		"category",
		"icon",
		"is_featured",
		"is_trending",
		"level_scheme",
	)


@admin.register(Level)
class LevelAdmin(admin.ModelAdmin):
	list_display = ("scheme", "code", "label", "order")
	list_filter = ("scheme",)
	search_fields = ("code", "label")
	ordering = ("scheme", "order")


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
	list_display = ("name", "slug")
	search_fields = ("name", "slug")
	prepopulated_fields = {"slug": ("name",)}
