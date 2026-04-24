"""
Serializers for Group Courses API.
"""
from datetime import date

from django.db import IntegrityError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import serializers

from catalog.models import Subject
from tutors.models import TutorProfile

from core.storage import public_cdn_url_for_key

from .models import (
    GroupCourse,
    CourseSchedule,
    CourseSession,
    CourseSubscription,
    SubscriptionPayment,
)


# ============================================================================
# Schedule Serializers
# ============================================================================

class CourseScheduleSerializer(serializers.ModelSerializer):
    """Schedule slot for a course."""
    
    weekdayName = serializers.SerializerMethodField()
    
    class Meta:
        model = CourseSchedule
        fields = ["weekday", "weekdayName", "start_time"]
        read_only_fields = ["weekdayName"]

    def get_weekdayName(self, obj) -> str:
        days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        return days[obj.weekday]


class CourseScheduleInputSerializer(serializers.Serializer):
    """Input for creating schedule slots."""
    
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    startTime = serializers.TimeField(format="%H:%M", input_formats=["%H:%M", "%H:%M:%S"])


# ============================================================================
# Course Serializers
# ============================================================================

class GroupCourseListSerializer(serializers.ModelSerializer):
    """Compact course info for lists."""
    
    subjectName = serializers.CharField(source="subject.name", read_only=True)
    subjectSlug = serializers.CharField(source="subject.slug", read_only=True)
    tutorName = serializers.SerializerMethodField()
    tutorAvatarUrl = serializers.CharField(source="tutor.avatar_url", read_only=True)
    activeStudents = serializers.IntegerField(source="active_students_count", read_only=True)
    spotsLeft = serializers.IntegerField(source="spots_left", read_only=True)
    isEnrollmentOpen = serializers.BooleanField(source="is_enrollment_open", read_only=True)
    isListed = serializers.BooleanField(source="is_listed", read_only=True)
    isEnrollmentClosed = serializers.BooleanField(source="enrollment_closed", read_only=True)
    totalPrice = serializers.IntegerField(source="total_price_uzs", read_only=True)
    isIndividual = serializers.BooleanField(source="is_individual", read_only=True)
    schedules = CourseScheduleSerializer(many=True, read_only=True)

    class Meta:
        model = GroupCourse
        fields = [
            "id",
            "title",
            "description",
            "courseType",
            "isIndividual",
            "subjectName",
            "subjectSlug",
            "tutorName",
            "tutorAvatarUrl",
            "levels",
            "durationMonths",
            "lessonsPerWeek",
            "lessonDurationMinutes",
            "maxStudents",
            "activeStudents",
            "spotsLeft",
            "monthlyPriceUzs",
            "totalPrice",
            "isEnrollmentOpen",
            "isListed",
            "isEnrollmentClosed",
            "startDate",
            "status",
            "coverImageUrl",
            "schedules",
            "createdAt",
        ]
        extra_kwargs = {
            "courseType": {"source": "course_type"},
            "durationMonths": {"source": "duration_months"},
            "lessonsPerWeek": {"source": "lessons_per_week"},
            "lessonDurationMinutes": {"source": "lesson_duration_minutes"},
            "maxStudents": {"source": "max_students"},
            "monthlyPriceUzs": {"source": "monthly_price_uzs"},
            "startDate": {"source": "start_date"},
            "coverImageUrl": {"source": "cover_image_url"},
            "createdAt": {"source": "created_at"},
        }

    def get_tutorName(self, obj) -> str:
        return f"{obj.tutor.first_name} {obj.tutor.last_name}".strip()


class GroupCourseDetailSerializer(GroupCourseListSerializer):
    """Full course details."""
    
    enrollmentStart = serializers.DateTimeField(source="enrollment_start", read_only=True)
    enrollmentEnd = serializers.DateTimeField(source="enrollment_end", read_only=True)
    tutorId = serializers.IntegerField(source="tutor.user_id", read_only=True)
    tutorHeadline = serializers.CharField(source="tutor.headline", read_only=True)
    tutorRating = serializers.DecimalField(
        source="tutor.rating",
        max_digits=3,
        decimal_places=2,
        read_only=True,
    )
    upcomingSessions = serializers.SerializerMethodField()

    class Meta(GroupCourseListSerializer.Meta):
        fields = GroupCourseListSerializer.Meta.fields + [
            "enrollmentStart",
            "enrollmentEnd",
            "tutorId",
            "tutorHeadline",
            "tutorRating",
            "upcomingSessions",
        ]

    def get_upcomingSessions(self, obj) -> list:
        now = timezone.now()
        sessions = obj.sessions.filter(
            start_at__gte=now,
            status=CourseSession.Status.SCHEDULED,
        ).order_by("start_at")[:5]
        return CourseSessionListSerializer(sessions, many=True).data


class GroupCourseCreateSerializer(serializers.Serializer):
    """Create a new course (individual or group) - tutor only."""
    
    courseType = serializers.ChoiceField(
        choices=["individual", "group"],
        default="group",
        help_text="Course type: 'individual' for 1:1, 'group' for multiple students",
    )
    title = serializers.CharField(max_length=200)
    description = serializers.CharField(required=False, allow_blank=True)
    subjectSlug = serializers.CharField(max_length=64)
    levels = serializers.ListField(
        child=serializers.CharField(max_length=32),
        required=False,
        default=list,
    )
    durationMonths = serializers.ChoiceField(choices=[3, 4, 6])
    lessonsPerWeek = serializers.IntegerField(min_value=1, max_value=7)
    lessonDurationMinutes = serializers.IntegerField(min_value=30, max_value=180)
    # maxStudents is optional for group, ignored for individual (auto-set to 1)
    maxStudents = serializers.IntegerField(min_value=1, max_value=50, required=False, default=10)
    # minStudents is optional, ignored for individual (auto-set to 1)
    minStudents = serializers.IntegerField(min_value=1, max_value=20, required=False, default=2)
    monthlyPriceUzs = serializers.IntegerField(min_value=50_000, max_value=50_000_000)
    startDate = serializers.DateField(required=False, allow_null=True)
    enrollmentStart = serializers.DateTimeField(required=False, allow_null=True)
    enrollmentEnd = serializers.DateTimeField(required=False, allow_null=True)
    schedules = CourseScheduleInputSerializer(many=True, required=False)
    coverImageKey = serializers.CharField(required=False, allow_blank=False)

    def validate_subjectSlug(self, value: str) -> str:
        if not Subject.objects.filter(slug=value).exists():
            raise serializers.ValidationError("Subject not found")
        return value

    def validate_startDate(self, value):
        if value and value < date.today():
            raise serializers.ValidationError("Start date cannot be in the past")
        return value

    def validate(self, attrs: dict) -> dict:
        course_type = attrs.get("courseType", "group")
        schedules = attrs.get("schedules", [])
        lessons_per_week = attrs.get("lessonsPerWeek", 2)
        
        if schedules and len(schedules) != lessons_per_week:
            raise serializers.ValidationError({
                "schedules": f"Must provide exactly {lessons_per_week} schedule slots"
            })

        if schedules:
            seen: set[tuple[int, object]] = set()
            for s in schedules:
                slot = (s["weekday"], s["startTime"])
                if slot in seen:
                    raise serializers.ValidationError(
                        {
                            "code": "COURSE_SCHEDULE_DUPLICATE",
                            "schedules": ["Duplicate schedule slots are not allowed"],
                        }
                    )
                seen.add(slot)
        
        # For individual courses, enforce max_students=1, min_students=1
        if course_type == "individual":
            attrs["maxStudents"] = 1
            attrs["minStudents"] = 1
        else:
            # Group courses must have at least 2 max students
            max_students = attrs.get("maxStudents", 10)
            if max_students < 2:
                raise serializers.ValidationError({
                    "maxStudents": "Group courses must have at least 2 max students"
                })
        
        return attrs

    def validate_coverImageKey(self, value: str) -> str:
        key = (value or "").strip()
        if not key:
            raise serializers.ValidationError("coverImageKey cannot be blank")

        # Basic hardening for traversal-like input.
        if ".." in key or "\\" in key:
            raise serializers.ValidationError("Invalid coverImageKey")

        user = self.context["request"].user
        allowed_prefix = f"course-covers/{user.id}/tmp/"
        if not key.startswith(allowed_prefix):
            raise serializers.ValidationError(f"Key must start with {allowed_prefix}")
        return key

    @transaction.atomic
    def create(self, validated_data: dict) -> GroupCourse:
        user = self.context["request"].user
        tutor = TutorProfile.objects.get(user=user)
        subject = Subject.objects.get(slug=validated_data["subjectSlug"])
        schedules_data = validated_data.pop("schedules", [])
        cover_key = (validated_data.pop("coverImageKey", None) or "").strip()
        course_type = validated_data.get("courseType", "group")
        
        course = GroupCourse.objects.create(
            tutor=tutor,
            subject=subject,
            course_type=course_type,
            title=validated_data["title"],
            description=validated_data.get("description", ""),
            levels=validated_data.get("levels", []),
            duration_months=validated_data["durationMonths"],
            lessons_per_week=validated_data["lessonsPerWeek"],
            lesson_duration_minutes=validated_data["lessonDurationMinutes"],
            max_students=validated_data.get("maxStudents", 1 if course_type == "individual" else 10),
            min_students=validated_data.get("minStudents", 1 if course_type == "individual" else 2),
            monthly_price_uzs=validated_data["monthlyPriceUzs"],
            start_date=validated_data.get("startDate"),
            enrollment_start=validated_data.get("enrollmentStart"),
            enrollment_end=validated_data.get("enrollmentEnd"),
            status=GroupCourse.Status.DRAFT,
            # Drafts should not be publicly visible until published.
            is_listed=False,
            enrollment_closed=False,
        )

        if cover_key:
            course.cover_image_url = public_cdn_url_for_key(cover_key)
            course.save(update_fields=["cover_image_url", "updated_at"])
        
        # Create schedules
        if schedules_data:
            schedule_objs = [
                CourseSchedule(
                    course=course,
                    weekday=s["weekday"],
                    start_time=s["startTime"],
                )
                for s in schedules_data
            ]
            try:
                CourseSchedule.objects.bulk_create(schedule_objs)
            except IntegrityError:
                raise serializers.ValidationError(
                    {
                        "code": "COURSE_SCHEDULE_DUPLICATE",
                        "schedules": ["Duplicate schedule slots are not allowed"],
                    }
                )
        
        return course


class GroupCourseUpdateSerializer(serializers.Serializer):
    """Update course details."""
    
    title = serializers.CharField(max_length=200, required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    subjectSlug = serializers.CharField(max_length=64, required=False)
    levels = serializers.ListField(
        child=serializers.CharField(max_length=32),
        required=False,
    )
    durationMonths = serializers.ChoiceField(choices=[3, 4, 6], required=False)
    lessonsPerWeek = serializers.IntegerField(min_value=1, max_value=7, required=False)
    lessonDurationMinutes = serializers.IntegerField(min_value=30, max_value=180, required=False)
    # Conditional rule:
    # - individual courses: maxStudents is always 1 (client value ignored/coerced)
    # - group courses: maxStudents must be >= 2
    maxStudents = serializers.IntegerField(min_value=1, max_value=50, required=False)
    minStudents = serializers.IntegerField(min_value=1, max_value=20, required=False)
    monthlyPriceUzs = serializers.IntegerField(min_value=50_000, max_value=50_000_000, required=False)
    startDate = serializers.DateField(required=False, allow_null=True)
    enrollmentStart = serializers.DateTimeField(required=False, allow_null=True)
    enrollmentEnd = serializers.DateTimeField(required=False, allow_null=True)
    schedules = CourseScheduleInputSerializer(many=True, required=False)
    coverImageKey = serializers.CharField(
        required=False,
        allow_blank=False,
        help_text=(
            "S3 key for uploaded course cover image. "
            "Use presign endpoints then PATCH with this key. "
            "Allowed prefixes: course-covers/{userId}/tmp/ or course-covers/{userId}/{courseId}/"
        ),
    )
    # Backward/alternate client naming: treat imageKey as coverImageKey
    imageKey = serializers.CharField(
        required=False,
        allow_blank=False,
        write_only=True,
        help_text="Alias for coverImageKey",
    )
    status = serializers.ChoiceField(
        choices=["draft", "published", "archived", "canceled"],
        required=False,
    )

    def validate_coverImageKey(self, value: str) -> str:
        key = (value or "").strip()
        if not key:
            raise serializers.ValidationError("coverImageKey cannot be blank")

        # Basic hardening for traversal-like input.
        if ".." in key or "\\" in key:
            raise serializers.ValidationError("Invalid coverImageKey")

        request = self.context.get("request")
        if not request:
            return key

        user = request.user
        course: GroupCourse | None = self.context.get("course")

        allowed_prefixes = [f"course-covers/{user.id}/tmp/"]
        if course is not None:
            allowed_prefixes.append(f"course-covers/{user.id}/{course.id}/")

        if not any(key.startswith(prefix) for prefix in allowed_prefixes):
            raise serializers.ValidationError(
                f"Key must start with {', '.join(allowed_prefixes)}"
            )

        return key

    def validate(self, attrs: dict) -> dict:
        course: GroupCourse | None = self.context.get("course")
        if not course:
            return attrs

        # Normalize alternate client field names
        if "imageKey" in attrs and "coverImageKey" not in attrs:
            attrs["coverImageKey"] = attrs.pop("imageKey")

        if "subjectSlug" in attrs:
            if not Subject.objects.filter(slug=attrs["subjectSlug"]).exists():
                raise serializers.ValidationError({"subjectSlug": "Subject not found"})

        structural_fields = {
            "durationMonths",
            "lessonsPerWeek",
            "lessonDurationMinutes",
            "schedules",
            "startDate",
        }

        # Some clients send a full PATCH payload (including unchanged structural fields).
        # In non-draft status, allow no-op structural fields but block real structural changes.
        if course.status != GroupCourse.Status.DRAFT:
            if "durationMonths" in attrs and attrs["durationMonths"] == course.duration_months:
                attrs.pop("durationMonths", None)
            if "lessonsPerWeek" in attrs and attrs["lessonsPerWeek"] == course.lessons_per_week:
                attrs.pop("lessonsPerWeek", None)
            if (
                "lessonDurationMinutes" in attrs
                and attrs["lessonDurationMinutes"] == course.lesson_duration_minutes
            ):
                attrs.pop("lessonDurationMinutes", None)
            if "startDate" in attrs and attrs["startDate"] == course.start_date:
                attrs.pop("startDate", None)
            if "schedules" in attrs:
                current_slots = {
                    (s.weekday, s.start_time)
                    for s in course.schedules.all()
                }
                incoming_slots = {
                    (s["weekday"], s["startTime"])
                    for s in (attrs.get("schedules") or [])
                }
                if incoming_slots == current_slots:
                    attrs.pop("schedules", None)

            if any(k in attrs for k in structural_fields):
                raise serializers.ValidationError(
                    {
                        "code": "COURSE_STRUCTURE_DRAFT_ONLY",
                        "nonFieldErrors": [
                            "Course structure can only be changed in draft status",
                        ],
                    }
                )

        if "schedules" in attrs:
            schedules = attrs.get("schedules") or []
            seen: set[tuple[int, object]] = set()
            for s in schedules:
                slot = (s["weekday"], s["startTime"])
                if slot in seen:
                    raise serializers.ValidationError(
                        {
                            "code": "COURSE_SCHEDULE_DUPLICATE",
                            "schedules": ["Duplicate schedule slots are not allowed"],
                        }
                    )
                seen.add(slot)

        if course.course_type == GroupCourse.CourseType.INDIVIDUAL:
            if "maxStudents" in attrs:
                attrs["maxStudents"] = 1
            if "minStudents" in attrs:
                attrs["minStudents"] = 1
        else:
            if attrs.get("maxStudents", course.max_students) < 2 and "maxStudents" in attrs:
                raise serializers.ValidationError(
                    {"maxStudents": "Group courses must have at least 2 max students"}
                )

        max_students = attrs.get("maxStudents", course.max_students)
        min_students = attrs.get("minStudents", course.min_students)
        if min_students > max_students:
            raise serializers.ValidationError(
                {"minStudents": "minStudents cannot be greater than maxStudents"}
            )

        if "maxStudents" in attrs and max_students < course.active_students_count:
            raise serializers.ValidationError(
                {"maxStudents": "maxStudents cannot be less than active students"}
            )

        if "schedules" in attrs:
            target_lessons_per_week = attrs.get("lessonsPerWeek", course.lessons_per_week)
            schedules = attrs.get("schedules") or []
            if len(schedules) != target_lessons_per_week:
                raise serializers.ValidationError(
                    {"schedules": f"Must provide exactly {target_lessons_per_week} schedule slots"}
                )

        return attrs


# ============================================================================
# Session Serializers
# ============================================================================

class CourseSessionListSerializer(serializers.ModelSerializer):
    """Compact session info."""
    
    courseName = serializers.CharField(source="course.title", read_only=True)
    courseType = serializers.CharField(source="course.course_type", read_only=True)
    durationMinutes = serializers.IntegerField(source="duration_minutes", read_only=True)

    class Meta:
        model = CourseSession
        fields = [
            "id",
            "sessionNumber",
            "courseName",
            "courseType",
            "title",
            "startAt",
            "endAt",
            "durationMinutes",
            "status",
            "roomUuid",
        ]
        extra_kwargs = {
            "sessionNumber": {"source": "session_number"},
            "startAt": {"source": "start_at"},
            "endAt": {"source": "end_at"},
            "roomUuid": {"source": "room_uuid"},
        }


class CourseSessionDetailSerializer(CourseSessionListSerializer):
    """Full session details with participants."""
    
    participantsCount = serializers.SerializerMethodField()
    attendedCount = serializers.IntegerField(source="attendance_count", read_only=True)
    recordingUrl = serializers.URLField(source="recording_url", read_only=True)

    class Meta(CourseSessionListSerializer.Meta):
        fields = CourseSessionListSerializer.Meta.fields + [
            "description",
            "participantsCount",
            "attendedCount",
            "recordingUrl",
        ]

    def get_participantsCount(self, obj) -> int:
        return obj.participants.count()


class DateOrDateTimeField(serializers.Field):
    def to_internal_value(self, data):
        if isinstance(data, date) and not hasattr(data, "hour"):
            return data
        if hasattr(data, "date") and callable(getattr(data, "date")):
            return data.date()

        if not isinstance(data, str):
            raise serializers.ValidationError("Invalid date")

        raw = data.strip()
        if not raw:
            raise serializers.ValidationError("This field may not be blank.")

        d = parse_date(raw)
        if d is not None:
            return d

        dt = parse_datetime(raw)
        if dt is not None:
            return dt.date()

        raise serializers.ValidationError("Invalid date")


class TutorSessionsQuerySerializer(serializers.Serializer):
    from_ = DateOrDateTimeField(source="from", required=False)
    to = DateOrDateTimeField(required=False)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=200, default=20)
    page = serializers.IntegerField(required=False, min_value=1, default=1)
    offset = serializers.IntegerField(required=False, min_value=0)


# ============================================================================
# Subscription Serializers
# ============================================================================

class CourseSubscriptionSerializer(serializers.ModelSerializer):
    """Student subscription info."""
    
    courseName = serializers.CharField(source="course.title", read_only=True)
    courseId = serializers.UUIDField(source="course.id", read_only=True)
    courseType = serializers.CharField(source="course.course_type", read_only=True)
    isIndividual = serializers.BooleanField(source="course.is_individual", read_only=True)
    tutorName = serializers.SerializerMethodField()
    monthsRemaining = serializers.IntegerField(source="months_remaining", read_only=True)
    totalPaid = serializers.IntegerField(source="total_paid", read_only=True)
    nextPaymentDate = serializers.SerializerMethodField()

    class Meta:
        model = CourseSubscription
        fields = [
            "id",
            "courseId",
            "courseName",
            "courseType",
            "isIndividual",
            "tutorName",
            "status",
            "startDate",
            "endDate",
            "currentPeriodStart",
            "currentPeriodEnd",
            "monthlyPriceUzs",
            "monthsRemaining",
            "totalPaid",
            "nextPaymentDate",
            "cancelAtPeriodEnd",
            "createdAt",
        ]
        extra_kwargs = {
            "startDate": {"source": "start_date"},
            "endDate": {"source": "end_date"},
            "currentPeriodStart": {"source": "current_period_start"},
            "currentPeriodEnd": {"source": "current_period_end"},
            "monthlyPriceUzs": {"source": "monthly_price_uzs"},
            "cancelAtPeriodEnd": {"source": "cancel_at_period_end"},
            "createdAt": {"source": "created_at"},
        }

    def get_tutorName(self, obj) -> str:
        return f"{obj.course.tutor.first_name} {obj.course.tutor.last_name}".strip()

    def get_nextPaymentDate(self, obj) -> str | None:
        if obj.status not in [CourseSubscription.Status.ACTIVE, CourseSubscription.Status.TRIAL]:
            return None
        # Next payment due at period end
        return obj.current_period_end.isoformat()


class MySubscriptionsItemsSerializer(serializers.Serializer):
    active = CourseSubscriptionSerializer(many=True)
    past = CourseSubscriptionSerializer(many=True)


class MySubscriptionsOutSerializer(serializers.Serializer):
    items = MySubscriptionsItemsSerializer()


class SubscribeSerializer(serializers.Serializer):
    """Subscribe to a course."""
    
    courseId = serializers.UUIDField()

    def validate_courseId(self, value):
        try:
            course = GroupCourse.objects.get(id=value)
        except GroupCourse.DoesNotExist:
            raise serializers.ValidationError("Course not found")
        
        if not course.is_enrollment_open:
            raise serializers.ValidationError("Enrollment is not open for this course")
        
        return value

    def validate(self, attrs: dict) -> dict:
        user = self.context["request"].user
        course_id = attrs["courseId"]
        
        # Check if already subscribed
        if CourseSubscription.objects.filter(
            course_id=course_id,
            student=user,
            status__in=[
                CourseSubscription.Status.PENDING,
                CourseSubscription.Status.ACTIVE,
                CourseSubscription.Status.TRIAL,
                CourseSubscription.Status.PAUSED,
            ],
        ).exists():
            raise serializers.ValidationError({
                "courseId": "You are already subscribed to this course"
            })
        
        return attrs


class CancelSubscriptionSerializer(serializers.Serializer):
    """Cancel subscription."""
    
    reason = serializers.CharField(required=False, allow_blank=True)
    immediate = serializers.BooleanField(default=False)


# ============================================================================
# Payment Serializers
# ============================================================================

class SubscriptionPaymentSerializer(serializers.ModelSerializer):
    """Payment info for subscription."""
    
    class Meta:
        model = SubscriptionPayment
        fields = [
            "id",
            "billingMonth",
            "periodStart",
            "periodEnd",
            "amountUzs",
            "status",
            "dueDate",
            "paidAt",
            "provider",
        ]
        extra_kwargs = {
            "billingMonth": {"source": "billing_month"},
            "periodStart": {"source": "period_start"},
            "periodEnd": {"source": "period_end"},
            "amountUzs": {"source": "amount_uzs"},
            "dueDate": {"source": "due_date"},
            "paidAt": {"source": "paid_at"},
        }


# ============================================================================
# Lesson Join (Jitsi) Serializers
# ============================================================================

class LessonJoinSerializer(serializers.Serializer):
    """Response for joining a lesson via Jitsi."""

    room = serializers.CharField()
    token = serializers.CharField()


