# students/serializers.py
from rest_framework import serializers

from .models import StudentProfile


class ActivityFeedEventSerializer(serializers.Serializer):
    id = serializers.CharField()
    type = serializers.CharField()
    title = serializers.CharField()
    subtitle = serializers.CharField(allow_blank=True)
    icon = serializers.CharField(allow_blank=True)
    related_ids = serializers.DictField(child=serializers.CharField(allow_null=True), allow_empty=True)
    created_at = serializers.DateTimeField()


class ActivityFeedOutSerializer(serializers.Serializer):
    items = ActivityFeedEventSerializer(many=True)
    limit = serializers.IntegerField()


class ActivityFeedQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(required=False, min_value=1, max_value=100, default=20)

    def validate_limit(self, v):
        # Already coerced if pure int; if user passed something like '20XYZ' DRF would reject before here.
        # Defensive: Accept int only; any failure will bubble as normal ValidationError.
        return v


# === Unified Student Sessions (Bookings + Group Course Sessions) ===

class StudentSessionsQuerySerializer(serializers.Serializer):
    from_ = serializers.DateField(source="from", required=False)
    to = serializers.DateField(required=False)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=200, default=50)
    offset = serializers.IntegerField(required=False, min_value=0, default=0)

    # Filtering helpers
    # - status=upcoming|history|scheduled|live|completed|canceled|all
    # - upcoming=true (legacy/FE convenience) -> status=upcoming
    # - history=true (legacy/FE convenience) -> status=history
    status = serializers.ChoiceField(
        required=False,
        choices=["all", "upcoming", "history", "scheduled", "live", "completed", "canceled"],
    )
    upcoming = serializers.BooleanField(required=False)
    history = serializers.BooleanField(required=False)


class UnifiedTutorSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    fullName = serializers.CharField(allow_blank=True)
    avatarUrl = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class UnifiedSubjectSerializer(serializers.Serializer):
    slug = serializers.CharField(allow_blank=True)
    name = serializers.CharField(allow_blank=True)


class UnifiedCourseSerializer(serializers.Serializer):
    id = serializers.CharField()
    title = serializers.CharField(allow_blank=True)
    subject = UnifiedSubjectSerializer(required=False, allow_null=True)


class UnifiedJoinSerializer(serializers.Serializer):
    allowed = serializers.BooleanField()
    endpoint = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class StudentSessionItemSerializer(serializers.Serializer):
    # 'individual' | 'group' (derived from course.course_type)
    type = serializers.ChoiceField(choices=["individual", "group"])

    # IDs
    id = serializers.CharField()
    bookingId = serializers.CharField(required=False, allow_blank=True)
    sessionId = serializers.CharField(required=False, allow_blank=True)

    # Timing
    startAtUTC = serializers.DateTimeField()
    endAtUTC = serializers.DateTimeField()
    startAtLocal = serializers.DateTimeField(required=False)
    endAtLocal = serializers.DateTimeField(required=False)

    status = serializers.CharField()
    title = serializers.CharField(required=False, allow_blank=True)

    tutor = UnifiedTutorSerializer(required=False, allow_null=True)
    subject = UnifiedSubjectSerializer(required=False, allow_null=True)
    course = UnifiedCourseSerializer(required=False, allow_null=True)
    sessionNumber = serializers.IntegerField(required=False)
    join = UnifiedJoinSerializer(required=False, allow_null=True)


class StudentSessionsDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    weekday = serializers.IntegerField()
    weekdayName = serializers.CharField()
    sessions = StudentSessionItemSerializer(many=True)


class StudentSessionsOutSerializer(serializers.Serializer):
    items = StudentSessionsDaySerializer(many=True)
    totalSessions = serializers.IntegerField()
    totalDays = serializers.IntegerField()
    limit = serializers.IntegerField()
    offset = serializers.IntegerField()
    hasMore = serializers.BooleanField()
    timezone = serializers.CharField()
    range = serializers.DictField()

class StudentLearningProfileSerializer(serializers.ModelSerializer):
    subjectSlugs = serializers.ListField(child=serializers.CharField(), source="subject_slugs")

    class Meta:
        model = StudentProfile
        fields = ["goals", "level", "subjectSlugs"]

    def validate_level(self, v):
        allowed = dict(StudentProfile.LEVEL_CHOICES).keys()
        if v and v not in allowed:
            raise serializers.ValidationError("Invalid level")
        return v


class StudentMeSerializer(serializers.ModelSerializer):
    firstName = serializers.CharField(source="first_name", required=False, allow_blank=True)
    lastName = serializers.CharField(source="last_name", required=False, allow_blank=True)
    birthDate = serializers.DateField(source="birth_date", required=False, allow_null=True)
    subjectSlugs = serializers.ListField(child=serializers.CharField(), source="subject_slugs", required=False)
    avatarUrl = serializers.URLField(source="avatar_url", required=False, allow_blank=True)

    class Meta:
        model = StudentProfile
        fields = [
            "firstName",
            "lastName",
            "birthDate",
            "avatarUrl",
            "location",
            "timezone",
            "goals",
            "level",
            "subjectSlugs",
        ]

    def validate_level(self, v):
        allowed = dict(StudentProfile.LEVEL_CHOICES).keys()
        if v and v not in allowed:
            raise serializers.ValidationError("Invalid level")
        return v
    
    def validate_timezone(self, v):
        """Validate timezone string"""
        if v:
            try:
                from zoneinfo import ZoneInfo
                ZoneInfo(v)
            except Exception:
                raise serializers.ValidationError("Invalid timezone")
        return v


class StudentAvatarUpdateSerializer(serializers.Serializer):
    key = serializers.CharField(max_length=512, required=False)
    url = serializers.URLField(required=False)

    from_ = serializers.DateField(source="from", required=False)
    to = serializers.DateField(required=False)
    period = serializers.ChoiceField(choices=["all", "month"], required=False)
