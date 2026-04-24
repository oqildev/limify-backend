from __future__ import annotations

from datetime import timedelta

from rest_framework import serializers


class StudentReviewListItemSerializer(serializers.Serializer):
    id = serializers.UUIDField(source="public_id")
    tutorId = serializers.IntegerField(source="tutor_id")
    tutorName = serializers.SerializerMethodField()
    tutorAvatar = serializers.SerializerMethodField()
    subject = serializers.SerializerMethodField()
    rating = serializers.IntegerField()
    teachingQuality = serializers.IntegerField(source="teaching_quality", required=False, allow_null=True)
    communicationSkills = serializers.IntegerField(source="communication_skills", required=False, allow_null=True)
    punctuality = serializers.IntegerField(required=False, allow_null=True)
    lessonPreparation = serializers.IntegerField(source="lesson_preparation", required=False, allow_null=True)
    submitAnonymously = serializers.BooleanField(source="is_anonymous")
    wouldRecommend = serializers.BooleanField(source="would_recommend")
    comment = serializers.CharField(allow_blank=True)
    reviewedAt = serializers.SerializerMethodField()
    lessonDate = serializers.SerializerMethodField()
    duration = serializers.SerializerMethodField()
    helpfulCount = serializers.IntegerField(required=False)
    reply = serializers.SerializerMethodField()

    def get_reviewedAt(self, obj):
        ts = getattr(obj, "created_at", None)
        try:
            return ts.date().isoformat() if ts else None
        except Exception:
            return None

    def get_tutorName(self, obj) -> str:
        tutor_user = getattr(obj, "tutor", None)
        tp = getattr(tutor_user, "tutor_profile", None) if tutor_user else None
        if tp and (getattr(tp, "first_name", "") or getattr(tp, "last_name", "")):
            return f"{tp.first_name} {tp.last_name}".strip()
        if tutor_user:
            full = f"{getattr(tutor_user, 'first_name', '')} {getattr(tutor_user, 'last_name', '')}".strip()
            return full or getattr(tutor_user, "phone", "") or str(getattr(tutor_user, "id", ""))
        return ""

    def get_tutorAvatar(self, obj):
        tutor_user = getattr(obj, "tutor", None)
        tp = getattr(tutor_user, "tutor_profile", None) if tutor_user else None
        return getattr(tp, "avatar_url", None) if tp else None

    def get_subject(self, obj) -> str:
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

    def get_reply(self, obj):
        rr = getattr(obj, "reply", None)
        if rr is not None and getattr(rr, "reply", ""):
            return {"text": rr.reply, "repliedAt": rr.created_at.date().isoformat()}
        legacy = (getattr(obj, "reply_text", "") or "").strip()
        if legacy:
            ts = getattr(obj, "reply_at", None)
            return {"text": legacy, "repliedAt": (ts.date().isoformat() if ts else None)}
        return None

    def get_lessonDate(self, obj):
        sp = getattr(obj, "session_participant", None)
        session = getattr(sp, "session", None) if sp else None
        try:
            return session.start_at.date().isoformat() if session else None
        except Exception:
            return None

    def get_duration(self, obj):
        sp = getattr(obj, "session_participant", None)
        session = getattr(sp, "session", None) if sp else None
        if not session:
            return None
        try:
            return int((session.end_at - session.start_at).total_seconds() // 60)
        except Exception:
            return None


class StudentPendingReviewItemSerializer(serializers.Serializer):
    lessonId = serializers.UUIDField(source="session_id")
    tutorId = serializers.SerializerMethodField()
    tutorName = serializers.SerializerMethodField()
    tutorAvatar = serializers.SerializerMethodField()
    subject = serializers.SerializerMethodField()
    lessonDate = serializers.SerializerMethodField()
    duration = serializers.SerializerMethodField()
    dueAt = serializers.SerializerMethodField()

    def get_tutorName(self, obj) -> str:
        session = getattr(obj, "session", None)
        course = getattr(session, "course", None) if session else None
        tutor_profile = getattr(course, "tutor", None) if course else None
        tutor_user = getattr(tutor_profile, "user", None) if tutor_profile else None

        if tutor_profile and (getattr(tutor_profile, "first_name", "") or getattr(tutor_profile, "last_name", "")):
            return f"{tutor_profile.first_name} {tutor_profile.last_name}".strip()

        if tutor_user:
            full = f"{getattr(tutor_user, 'first_name', '')} {getattr(tutor_user, 'last_name', '')}".strip()
            return full or getattr(tutor_user, "phone", "") or str(getattr(tutor_user, "id", ""))

        return ""

    def get_tutorId(self, obj):
        session = getattr(obj, "session", None)
        course = getattr(session, "course", None) if session else None
        tutor_profile = getattr(course, "tutor", None) if course else None
        tutor_user = getattr(tutor_profile, "user", None) if tutor_profile else None
        return getattr(tutor_user, "id", None) if tutor_user else None

    def get_tutorAvatar(self, obj):
        session = getattr(obj, "session", None)
        course = getattr(session, "course", None) if session else None
        tutor_profile = getattr(course, "tutor", None) if course else None
        return getattr(tutor_profile, "avatar_url", None) if tutor_profile else None

    def get_subject(self, obj) -> str:
        session = getattr(obj, "session", None)
        course = getattr(session, "course", None) if session else None
        subj = getattr(course, "subject", None) if course else None
        return getattr(subj, "name", "") or getattr(subj, "slug", "") or ""

    def get_lessonDate(self, obj):
        try:
            return obj.session.start_at.date().isoformat()
        except Exception:
            return None

    def get_duration(self, obj):
        session = getattr(obj, "session", None)
        if not session:
            return None
        try:
            return int((session.end_at - session.start_at).total_seconds() // 60)
        except Exception:
            return None

    def get_dueAt(self, obj):
        session = getattr(obj, "session", None)
        if not session:
            return None
        try:
            # UX expectation: review is due within a week after lesson completion.
            due = session.end_at + timedelta(days=7)
            return due.date().isoformat()
        except Exception:
            return None
