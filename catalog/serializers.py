from rest_framework import serializers
from .models import Subject, Tag, Level, LevelScheme, SubjectCategory
from .services import get_subject_stats


class SubjectSerializer(serializers.ModelSerializer):
    """Basic subject serializer for simple listings."""
    levelScheme = serializers.CharField(source="level_scheme")
    
    class Meta:
        model = Subject
        fields = ["id", "name", "slug", "description", "levelScheme"]


class SubjectCardSerializer(serializers.ModelSerializer):
    """Subject card serializer for the Subjects listing page."""
    category = serializers.CharField()
    icon = serializers.CharField()
    tags = serializers.SerializerMethodField()
    tutorsCount = serializers.SerializerMethodField()
    priceRange = serializers.SerializerMethodField()
    averageRating = serializers.SerializerMethodField()
    levels = serializers.SerializerMethodField()
    levelScheme = serializers.CharField(source="level_scheme")
    
    class Meta:
        model = Subject
        fields = [
            "id", "name", "slug", "description", "category", "icon",
            "tags", "tutorsCount", "priceRange", "averageRating",
            "levels", "levelScheme",
        ]

    def _stats(self, obj: Subject) -> dict:
        stats_by_slug = self.context.get("statsBySlug") if hasattr(self, "context") else None
        if isinstance(stats_by_slug, dict):
            s = stats_by_slug.get(obj.slug)
            if isinstance(s, dict):
                return s
        return get_subject_stats(obj.slug)
    
    def get_tags(self, obj: Subject) -> list[str]:
        """Return tags like 'Featured', 'Trending' based on flags."""
        tags = []
        if obj.is_featured:
            tags.append("Featured")
        if obj.is_trending:
            tags.append("Trending")
        return tags
    
    def get_tutorsCount(self, obj: Subject) -> int:
        """Get number of tutors teaching this subject."""
        return int(self._stats(obj).get("tutorsCount", 0) or 0)
    
    def get_priceRange(self, obj: Subject) -> dict:
        """Get price range for this subject."""
        stats = self._stats(obj)
        return {
            "min": stats.get("priceMin"),
            "max": stats.get("priceMax"),
        }
    
    def get_averageRating(self, obj: Subject) -> float:
        """Get average rating of tutors teaching this subject."""
        return float(self._stats(obj).get("averageRating", 0.0) or 0.0)
    
    def get_levels(self, obj: Subject) -> list[str]:
        """Get available levels for this subject."""
        return list(self._stats(obj).get("levels", []) or [])


class SubjectDetailSerializer(serializers.ModelSerializer):
    """Detailed subject serializer with full stats."""
    category = serializers.CharField()
    icon = serializers.CharField()
    tags = serializers.SerializerMethodField()
    tutorsCount = serializers.SerializerMethodField()
    priceRange = serializers.SerializerMethodField()
    averageRating = serializers.SerializerMethodField()
    levels = serializers.SerializerMethodField()
    levelScheme = serializers.CharField(source="level_scheme")
    
    class Meta:
        model = Subject
        fields = [
            "id", "name", "slug", "description", "category", "icon",
            "tags", "tutorsCount", "priceRange", "averageRating",
            "levels", "levelScheme",
        ]

    def _stats(self, obj: Subject) -> dict:
        # Detail view currently calls get_subject_stats directly; keep context support for symmetry.
        stats_by_slug = self.context.get("statsBySlug") if hasattr(self, "context") else None
        if isinstance(stats_by_slug, dict):
            s = stats_by_slug.get(obj.slug)
            if isinstance(s, dict):
                return s
        return get_subject_stats(obj.slug)
    
    def get_tags(self, obj: Subject) -> list[str]:
        """Return tags like 'Featured', 'Trending' based on flags."""
        tags = []
        if obj.is_featured:
            tags.append("Featured")
        if obj.is_trending:
            tags.append("Trending")
        return tags
    
    def get_tutorsCount(self, obj: Subject) -> int:
        """Get number of tutors teaching this subject."""
        return int(self._stats(obj).get("tutorsCount", 0) or 0)
    
    def get_priceRange(self, obj: Subject) -> dict:
        """Get price range for this subject."""
        stats = self._stats(obj)
        return {
            "min": stats.get("priceMin"),
            "max": stats.get("priceMax"),
        }
    
    def get_averageRating(self, obj: Subject) -> float:
        """Get average rating of tutors teaching this subject."""
        return float(self._stats(obj).get("averageRating", 0.0) or 0.0)
    
    def get_levels(self, obj: Subject) -> list[str]:
        """Get available levels for this subject."""
        return list(self._stats(obj).get("levels", []) or [])


class SubjectSearchSerializer(serializers.Serializer):
    """Query parameters for subject search."""
    q = serializers.CharField(required=False, allow_blank=True, max_length=120)
    category = serializers.ChoiceField(choices=SubjectCategory.choices, required=False)
    level = serializers.CharField(required=False, allow_blank=True, max_length=32)
    ratingMin = serializers.DecimalField(required=False, min_value=0, max_value=5, max_digits=3, decimal_places=2)
    sort = serializers.ChoiceField(
        required=False,
        choices=["popularity", "rating", "price_low", "price_high", "name"],
        default="popularity",
    )
    page = serializers.IntegerField(required=False, min_value=1, default=1)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=50, default=20)


class SubjectsListingStatsSerializer(serializers.Serializer):
    subjectsCount = serializers.IntegerField()
    tutorsCount = serializers.IntegerField()
    subjectsCountLabel = serializers.CharField()
    tutorsCountLabel = serializers.CharField()


class SubjectSearchPaginationSerializer(serializers.Serializer):
    page = serializers.IntegerField()
    limit = serializers.IntegerField()
    total = serializers.IntegerField()
    totalPages = serializers.IntegerField()
    hasNext = serializers.BooleanField()
    hasPrev = serializers.BooleanField()


class SubjectSearchResponseSerializer(serializers.Serializer):
    items = SubjectCardSerializer(many=True)
    stats = SubjectsListingStatsSerializer()
    pagination = SubjectSearchPaginationSerializer()


class SubjectHighlightsQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(required=False, min_value=1, max_value=24, default=12)


class SubjectHighlightItemSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    tutorsCount = serializers.IntegerField()
    tutorSearchParams = serializers.DictField()


class SubjectHighlightsResponseSerializer(serializers.Serializer):
    items = SubjectHighlightItemSerializer(many=True)


class SubjectCategoryOptionSerializer(serializers.Serializer):
    value = serializers.CharField()
    label = serializers.CharField()


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ["id", "name", "slug"]


class LevelsSerializer(serializers.Serializer):
    scheme = serializers.ChoiceField(choices=LevelScheme.choices)
    codes = serializers.ListField(child=serializers.CharField())
