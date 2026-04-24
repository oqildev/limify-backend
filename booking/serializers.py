from rest_framework import serializers


class BookingPreviewSerializer(serializers.Serializer):
    id = serializers.CharField()
    startAtUTC = serializers.DateTimeField(source="start_at")
    endAtUTC = serializers.DateTimeField(source="end_at")
    durationMin = serializers.IntegerField(source="duration_min")
    subject = serializers.CharField(source="subject_name")
    subjectSlug = serializers.CharField(source="subject_slug", allow_null=True)
    status = serializers.CharField()


class TutorTodayLessonSerializer(BookingPreviewSerializer):
    student = serializers.SerializerMethodField()

    def get_student(self, obj):
        u = obj.student
        sp = getattr(u, "student_profile", None)
        avatar = getattr(sp, "avatar_url", None) or getattr(u, "avatar_url", None)
        return {"id": str(u.id), "fullName": f"{u.first_name} {u.last_name}".strip(), "avatarUrl": avatar}


class StudentUpcomingLessonSerializer(BookingPreviewSerializer):
    tutor = serializers.SerializerMethodField()

    def get_tutor(self, obj):
        u = obj.tutor
        tp = getattr(u, "tutor_profile", None)
        avatar = getattr(tp, "avatar_url", None) or getattr(u, "avatar_url", None)
        return {"id": str(u.id), "fullName": f"{u.first_name} {u.last_name}".strip(), "avatarUrl": avatar}

