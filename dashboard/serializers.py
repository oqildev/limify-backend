from rest_framework import serializers


class SoftBlockSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    data = serializers.JSONField(required=False)
    error = serializers.CharField(required=False, allow_blank=True)


class StudentDashboardOut(serializers.Serializer):
    role = serializers.CharField()
    profileProgress = SoftBlockSerializer()
    summaryCards = SoftBlockSerializer()
    nextLesson = SoftBlockSerializer()
    recommendedTutors = SoftBlockSerializer()
    upcomingLessons = SoftBlockSerializer()
    learningProgress = SoftBlockSerializer()
    # Group courses
    groupSubscriptions = SoftBlockSerializer(required=False)
    upcomingGroupSessions = SoftBlockSerializer(required=False)
    # Other
    recentMessages = SoftBlockSerializer()
    tasks = SoftBlockSerializer()
    reviewsPending = SoftBlockSerializer()
    notifications = SoftBlockSerializer()


class TutorDashboardOut(serializers.Serializer):
    role = serializers.CharField()
    profileProgress = SoftBlockSerializer()
    profileVisibility = SoftBlockSerializer(required=False)  # Visibility in search
    summaryCards = SoftBlockSerializer()
    todayLessons = SoftBlockSerializer()
    bookingRequests = SoftBlockSerializer()
    thisMonthStats = SoftBlockSerializer()
    notifications = SoftBlockSerializer(required=False)
    # Group courses
    groupCourses = SoftBlockSerializer(required=False)
    todayGroupSessions = SoftBlockSerializer(required=False)
    groupEarnings = SoftBlockSerializer(required=False)
