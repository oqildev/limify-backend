from __future__ import annotations

from rest_framework import serializers


class ReviewReplyInSerializer(serializers.Serializer):
    reply = serializers.CharField(min_length=3, max_length=1000, allow_blank=False, trim_whitespace=True)


class ReviewSubmitInSerializer(serializers.Serializer):
    lessonId = serializers.UUIDField()
    rating = serializers.IntegerField(min_value=1, max_value=5)
    teachingQuality = serializers.IntegerField(min_value=1, max_value=5, required=False)
    communicationSkills = serializers.IntegerField(min_value=1, max_value=5, required=False)
    punctuality = serializers.IntegerField(min_value=1, max_value=5, required=False)
    lessonPreparation = serializers.IntegerField(min_value=1, max_value=5, required=False)
    submitAnonymously = serializers.BooleanField(required=False, default=False)
    wouldRecommend = serializers.BooleanField(required=False, default=True)
    comment = serializers.CharField(required=False, allow_blank=True, max_length=2000, trim_whitespace=True)

    def validate_comment(self, value: str):
        # Optional, but if present (non-empty after trim), enforce minimum length.
        v = (value or "").strip()
        if v and len(v) < 5:
            raise serializers.ValidationError("Ensure this field has at least 5 characters.")
        return value


class ReviewUpdateInSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5, required=False)
    teachingQuality = serializers.IntegerField(min_value=1, max_value=5, required=False)
    communicationSkills = serializers.IntegerField(min_value=1, max_value=5, required=False)
    punctuality = serializers.IntegerField(min_value=1, max_value=5, required=False)
    lessonPreparation = serializers.IntegerField(min_value=1, max_value=5, required=False)
    submitAnonymously = serializers.BooleanField(required=False)
    wouldRecommend = serializers.BooleanField(required=False)
    comment = serializers.CharField(required=False, allow_blank=True, max_length=2000, trim_whitespace=True)

    def validate_comment(self, value: str):
        v = (value or "").strip()
        if v and len(v) < 5:
            raise serializers.ValidationError("Ensure this field has at least 5 characters.")
        return value


class TutorReviewReplyOutSerializer(serializers.Serializer):
    text = serializers.CharField()
    repliedAt = serializers.DateField()


class TutorReviewListItemSerializer(serializers.Serializer):
    id = serializers.UUIDField(source="public_id")
    studentName = serializers.SerializerMethodField()
    studentAvatar = serializers.SerializerMethodField()
    studentLevel = serializers.SerializerMethodField()
    subject = serializers.SerializerMethodField()
    duration = serializers.SerializerMethodField()
    rating = serializers.IntegerField()
    comment = serializers.CharField(allow_blank=True)
    lessonDate = serializers.SerializerMethodField()
    reviewedAt = serializers.SerializerMethodField()
    totalLessonsWithTutor = serializers.IntegerField(required=False)
    helpfulCount = serializers.IntegerField(required=False)
    reply = serializers.SerializerMethodField()

    def get_reviewedAt(self, obj):
        ts = getattr(obj, "created_at", None)
        try:
            return ts.date().isoformat() if ts else None
        except Exception:
            return None

    def get_studentName(self, obj) -> str:
        u = getattr(obj, "student", None)
        if not u:
            return ""
        full = f"{getattr(u, 'first_name', '')} {getattr(u, 'last_name', '')}".strip()
        return full or getattr(u, "phone", "") or str(getattr(u, "id", ""))

    def get_studentAvatar(self, obj):
        u = getattr(obj, "student", None)
        sp = getattr(u, "student_profile", None) if u else None
        return getattr(sp, "avatar_url", None) if sp else None

    def get_studentLevel(self, obj):
        u = getattr(obj, "student", None)
        sp = getattr(u, "student_profile", None) if u else None
        return getattr(sp, "level", None) or None

    def get_subject(self, obj):
        sp = getattr(obj, "session_participant", None)
        if sp is not None:
            session = getattr(sp, "session", None)
            course = getattr(session, "course", None) if session else None
            subj = getattr(course, "subject", None) if course else None
            if subj is not None:
                return getattr(subj, "name", "") or getattr(subj, "slug", "") or ""

        b = getattr(obj, "booking", None)
        if b is not None:
            return getattr(b, "subject_name", "") or getattr(b, "subject_slug", "") or ""

        return ""

    def get_duration(self, obj):
        sp = getattr(obj, "session_participant", None)
        if sp is not None:
            session = getattr(sp, "session", None)
            if session is None:
                return None
            try:
                return int((session.end_at - session.start_at).total_seconds() // 60)
            except Exception:
                return None

        b = getattr(obj, "booking", None)
        if b is not None:
            return getattr(b, "duration_min", None)

        return None

    def get_lessonDate(self, obj):
        sp = getattr(obj, "session_participant", None)
        if sp is not None:
            session = getattr(sp, "session", None)
            if session is None:
                return None
            try:
                return session.start_at.date().isoformat()
            except Exception:
                return None

        b = getattr(obj, "booking", None)
        if b is not None:
            try:
                return b.start_at.date().isoformat()
            except Exception:
                return None

        return None

    def get_reply(self, obj):
        # Prefer new ReviewReply model.
        rr = getattr(obj, "reply", None)
        if rr is not None and getattr(rr, "reply", ""):
            try:
                return {"text": rr.reply, "repliedAt": rr.created_at.date().isoformat()}
            except Exception:
                return {"text": rr.reply, "repliedAt": None}

        # Fallback for legacy reply fields.
        legacy = (getattr(obj, "reply_text", "") or "").strip()
        if legacy:
            ts = getattr(obj, "reply_at", None)
            return {"text": legacy, "repliedAt": (ts.date().isoformat() if ts else None)}

        return None


class TutorRatingsSummaryOutSerializer(serializers.Serializer):
    averageRating = serializers.FloatField()
    totalReviews = serializers.IntegerField()
    last30DaysAverage = serializers.FloatField()
    distribution = serializers.DictField(child=serializers.IntegerField())

    # Dashboard extras (optional; keep backward compatible)
    thisMonth = serializers.DictField(required=False)
    platform = serializers.DictField(required=False)
    responseRate = serializers.FloatField(required=False)
    trends = serializers.ListField(required=False)
    subjects = serializers.ListField(required=False)
    topSubjectRank = serializers.DictField(required=False, allow_null=True)
