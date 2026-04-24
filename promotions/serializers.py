from __future__ import annotations

from django.core.cache import cache

from rest_framework import serializers

from courses.models import GroupCourse
from .models import PromoCampaign


def _get_courses_count_for_subject(subject_slug: str) -> int:
    """Get public courses count for a subject slug (cached 60s)."""
    if not subject_slug:
        return 0
    cache_key = f"promo:courses_count:{subject_slug}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    count = GroupCourse.objects.filter(
        subject__slug=subject_slug,
        status__in=[
            GroupCourse.Status.PUBLISHED,
            GroupCourse.Status.IN_PROGRESS,
            GroupCourse.Status.FULL,
        ],
    ).count()
    cache.set(cache_key, count, timeout=60)
    return count


class PromotionCarouselItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    titles = serializers.DictField()  # {"uz": "...", "ru": "...", "en": "..."}
    subtitles = serializers.DictField()  # {"uz": "...", "ru": "...", "en": "..."}
    imageUrl = serializers.URLField()
    placement = serializers.CharField()
    audienceType = serializers.CharField()
    subjectSlug = serializers.CharField(allow_blank=True)
    coursesCount = serializers.IntegerField()

    isSponsored = serializers.BooleanField()

    tutorId = serializers.IntegerField()
    tutorName = serializers.CharField()
    tutorAvatarUrl = serializers.CharField(allow_null=True)

    @staticmethod
    def from_campaign(c: PromoCampaign) -> dict:
        tp = c.creative.tutor
        tutor_name = f"{tp.first_name} {tp.last_name}".strip()
        subject_slug = c.creative.subject_slug or ""
        return {
            "id": c.id,
            "titles": c.creative.titles or {},
            "subtitles": c.creative.subtitles or {},
            "imageUrl": c.creative.image_url,
            "placement": c.creative.placement,
            "audienceType": c.creative.audience_type,
            "subjectSlug": subject_slug,
            "coursesCount": _get_courses_count_for_subject(subject_slug),
            "isSponsored": True,
            "tutorId": tp.user_id,
            "tutorName": tutor_name,
            "tutorAvatarUrl": getattr(tp, "avatar_url", None) or None,
        }
