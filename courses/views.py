"""
API Views for Group Courses.
"""
import os
import uuid
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated, AllowAny
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiResponse

from core.storage import generate_presigned_s3_put, public_cdn_url_for_key
from core.jitsi import generate_jitsi_jwt
from core.problem import problem
from tutors.models import TutorProfile
from catalog.models import Subject

from .models import (
    GroupCourse,
    CourseSchedule,
    CourseSession,
    CourseSubscription,
    SessionParticipant,
    SubscriptionPayment,
    GroupClassroom,
)
from .serializers import (
    GroupCourseListSerializer,
    GroupCourseDetailSerializer,
    GroupCourseCreateSerializer,
    GroupCourseUpdateSerializer,
    CourseSessionListSerializer,
    CourseSessionDetailSerializer,
    TutorSessionsQuerySerializer,
    CourseSubscriptionSerializer,
    MySubscriptionsOutSerializer,
    SubscribeSerializer,
    CancelSubscriptionSerializer,
    SubscriptionPaymentSerializer,
    LessonJoinSerializer,
)
from .services import (
    CourseSessionGenerator,
    SubscriptionService,
    SessionAccessService,
)
from notifications.services.in_app import create_in_app_notification


# ============================================================================
# Public Course Views
# ============================================================================

class GroupCourseListView(APIView):
    """
    List published courses (both individual and group).
    Public endpoint for browsing.
    """
    permission_classes = [AllowAny]

    @extend_schema(
        summary="List courses",
        description="List all published courses. Filter by type, subject, or tutor.",
        parameters=[
            OpenApiParameter(name="type", type=str, description="Filter by course type: 'individual' or 'group'"),
            OpenApiParameter(name="subject", type=str, description="Filter by subject slug"),
            OpenApiParameter(name="tutor", type=int, description="Filter by tutor ID"),
            OpenApiParameter(name="status", type=str, description="Filter by status"),
            OpenApiParameter(name="limit", type=int, description="Limit results"),
            OpenApiParameter(name="offset", type=int, description="Offset for pagination"),
        ],
        responses={200: GroupCourseListSerializer(many=True)},
    )
    def get(self, request):
        qs = GroupCourse.objects.filter(
            is_listed=True,
            status__in=[
                GroupCourse.Status.PUBLISHED,
                GroupCourse.Status.FULL,
                GroupCourse.Status.IN_PROGRESS,
            ]
        ).select_related("tutor", "subject").prefetch_related("schedules")

        # Filter by course type
        course_type = request.GET.get("type")
        if course_type in ["individual", "group"]:
            qs = qs.filter(course_type=course_type)

        # Filters
        subject = request.GET.get("subject")
        if subject:
            qs = qs.filter(subject__slug=subject)

        tutor_id = request.GET.get("tutor")
        if tutor_id:
            qs = qs.filter(tutor__user_id=tutor_id)

        # Pagination
        limit = min(int(request.GET.get("limit", 20)), 50)
        offset = int(request.GET.get("offset", 0))
        
        total = qs.count()
        courses = qs[offset:offset + limit]

        return Response({
            "items": GroupCourseListSerializer(courses, many=True).data,
            "total": total,
            "limit": limit,
            "offset": offset,
        })


class GroupCourseDetailView(APIView):
    """
    Get course details.
    """
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Get group course details",
        responses={200: GroupCourseDetailSerializer},
    )
    def get(self, request, course_id):
        try:
            course = GroupCourse.objects.select_related(
                "tutor", "subject"
            ).prefetch_related("schedules", "sessions").get(id=course_id)
        except GroupCourse.DoesNotExist:
            return problem(404, "NOT_FOUND", detail="Course not found", request=request)

        return Response(GroupCourseDetailSerializer(course).data)


# ============================================================================
# Tutor Course Management
# ============================================================================

class TutorCoursesView(APIView):
    """
    Tutor's own courses management.
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List tutor's courses",
        description="List all courses created by the authenticated tutor. Filter by type.",
        parameters=[
            OpenApiParameter(name="type", type=str, description="Filter by course type: 'individual' or 'group'"),
        ],
        responses={200: GroupCourseListSerializer(many=True)},
    )
    def get(self, request):
        try:
            tutor = TutorProfile.objects.get(user=request.user)
        except TutorProfile.DoesNotExist:
            return problem(403, "NOT_TUTOR", detail="Not a tutor", request=request)

        courses = GroupCourse.objects.filter(
            tutor=tutor
        ).select_related("subject").prefetch_related("schedules")
        
        # Filter by course type
        course_type = request.GET.get("type")
        if course_type in ["individual", "group"]:
            courses = courses.filter(course_type=course_type)
        
        courses = courses.order_by("-created_at")

        return Response({
            "items": GroupCourseListSerializer(courses, many=True).data,
        })

    @extend_schema(
        summary="Create a course (individual or group)",
        description="Create a new course. Set courseType='individual' for 1:1 courses (maxStudents automatically set to 1).",
        request=GroupCourseCreateSerializer,
        responses={201: GroupCourseDetailSerializer},
    )
    def post(self, request):
        try:
            TutorProfile.objects.get(user=request.user)
        except TutorProfile.DoesNotExist:
            return problem(403, "NOT_TUTOR", detail="Not a tutor", request=request)

        legacy_cover = request.data.get("coverImageUrl")
        if legacy_cover not in (None, ""):
            return problem(
                400,
                "COVER_URL_NOT_SUPPORTED",
                detail="coverImageUrl is not supported. Use presign + coverImageKey attach flow",
                request=request,
            )

        serializer = GroupCourseCreateSerializer(
            data=request.data,
            context={"request": request},
        )
        if not serializer.is_valid():
            # Route through global exception handler to normalize to RFC7807
            # and map serializer errors into "fields".
            raise ValidationError({"code": "VALIDATION_ERROR", **serializer.errors})

        course = serializer.save()
        return Response(
            GroupCourseDetailSerializer(course).data,
            status=201,
        )


class TutorCourseDetailView(APIView):
    """
    Manage a specific course.
    """
    permission_classes = [IsAuthenticated]

    def get_course(self, request, course_id):
        try:
            course = GroupCourse.objects.select_related("tutor").get(id=course_id)
        except GroupCourse.DoesNotExist:
            return None, Response(
                problem(404, "NOT_FOUND", detail="Course not found", request=request),
                status=404,
            )

        if course.tutor.user_id != request.user.id:
            return None, Response(
                problem(403, "FORBIDDEN", detail="Not your course", request=request),
                status=403,
            )

        return course, None

    @extend_schema(
        summary="Update course",
        description=(
            "Partially update a tutor-owned course. "
            "To update the course cover image, upload an image via the presign endpoints and then PATCH with "
            "`coverImageKey` (or legacy alias `imageKey`). "
            "Accepted key prefixes: `course-covers/{userId}/tmp/` or `course-covers/{userId}/{courseId}/`. "
            "Cover updates are allowed even when the course is not in draft status. "
            "Course structure changes (schedules/lessonsPerWeek/lessonDurationMinutes/durationMonths/startDate) are draft-only. "
            "Do not send `coverImageUrl` directly."
        ),
        request=GroupCourseUpdateSerializer,
        responses={200: GroupCourseDetailSerializer},
    )
    def patch(self, request, course_id):
        course, error = self.get_course(request, course_id)
        if error:
            return error

        serializer = GroupCourseUpdateSerializer(
            data=request.data,
            context={"request": request, "course": course},
        )
        if not serializer.is_valid():
            raise ValidationError({"code": "VALIDATION_ERROR", **serializer.errors})

        data = serializer.validated_data
        
        # Update allowed fields
        update_fields = []
        if "title" in data:
            course.title = data["title"]
            update_fields.append("title")
        if "description" in data:
            course.description = data["description"]
            update_fields.append("description")
        if "subjectSlug" in data:
            course.subject = Subject.objects.get(slug=data["subjectSlug"])
            update_fields.append("subject")
        if "levels" in data:
            course.levels = data["levels"]
            update_fields.append("levels")
        if "durationMonths" in data:
            course.duration_months = data["durationMonths"]
            update_fields.append("duration_months")
        if "lessonsPerWeek" in data:
            course.lessons_per_week = data["lessonsPerWeek"]
            update_fields.append("lessons_per_week")
        if "lessonDurationMinutes" in data:
            course.lesson_duration_minutes = data["lessonDurationMinutes"]
            update_fields.append("lesson_duration_minutes")
        if "maxStudents" in data:
            course.max_students = data["maxStudents"]
            update_fields.append("max_students")
        if "minStudents" in data:
            course.min_students = data["minStudents"]
            update_fields.append("min_students")
        if "monthlyPriceUzs" in data:
            course.monthly_price_uzs = data["monthlyPriceUzs"]
            update_fields.append("monthly_price_uzs")
        if "startDate" in data:
            course.start_date = data["startDate"]
            update_fields.append("start_date")
        if "enrollmentStart" in data:
            course.enrollment_start = data["enrollmentStart"]
            update_fields.append("enrollment_start")
        if "enrollmentEnd" in data:
            course.enrollment_end = data["enrollmentEnd"]
            update_fields.append("enrollment_end")
        if "coverImageKey" in data:
            key = data["coverImageKey"].strip()
            course.cover_image_url = public_cdn_url_for_key(key)
            update_fields.append("cover_image_url")
        if "status" in data:
            # Publishing requires session generation. Enforce using the /publish endpoint.
            if data["status"] == GroupCourse.Status.PUBLISHED:
                return problem(
                    400,
                    "USE_PUBLISH_ENDPOINT",
                    detail="Use /v1/tutors/me/courses/{course_id}/publish to publish and generate sessions.",
                    request=request,
                )
            course.status = data["status"]
            update_fields.append("status")

        if "schedules" in data:
            course.schedules.all().delete()
            for schedule_data in data["schedules"]:
                CourseSchedule.objects.create(
                    course=course,
                    weekday=schedule_data["weekday"],
                    start_time=schedule_data["startTime"],
                )

        if update_fields:
            update_fields.append("updated_at")
            course.save(update_fields=update_fields)
        elif "schedules" in data:
            # schedules updated without touching direct model fields
            course.save(update_fields=["updated_at"])

        return Response(GroupCourseDetailSerializer(course).data)


class TutorCourseCoverTmpPresignView(APIView):
    """Generate presigned PUT URL for a course cover image before course exists (tutor only)."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'uploads_presign'

    @extend_schema(
        summary="Presign tmp GroupCourse cover upload (tutor)",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string"},
                    "contentType": {"type": "string"},
                    "contentLength": {"type": "integer"},
                },
                "required": ["contentType", "contentLength"],
            }
        },
        responses={200: OpenApiResponse(description="Presigned upload URL with key and publicUrl")},
    )
    def post(self, request):
        try:
            TutorProfile.objects.get(user=request.user)
        except TutorProfile.DoesNotExist:
            return problem(403, "NOT_TUTOR", detail="Not a tutor", request=request)

        filename = (request.data.get("filename") or "").strip()
        content_type = (request.data.get("contentType") or "").strip()
        content_length = int(request.data.get("contentLength") or 0)

        if not content_type or content_length <= 0:
            return problem(
                400,
                "PRESIGN_INVALID",
                detail="contentType and contentLength are required",
                request=request,
            )

        if not content_type.startswith("image/"):
            return problem(415, "FILE_TYPE_UNSUPPORTED", detail=content_type, request=request)

        ext = ""
        if filename:
            _, ext = os.path.splitext(filename)
            ext = (ext or "").lower()
            if len(ext) > 12:
                ext = ""
        if not ext:
            if content_type == "image/jpeg":
                ext = ".jpg"
            elif content_type == "image/png":
                ext = ".png"
            elif content_type == "image/webp":
                ext = ".webp"
            else:
                ext = ".jpg"

        max_mb = 10
        if content_length > max_mb * 1024 * 1024:
            return problem(413, "FILE_TOO_LARGE", detail=f"Max size is {max_mb} MB", request=request)

        key = f"course-covers/{request.user.id}/tmp/{uuid.uuid4().hex}{ext}"
        sse = settings.AWS_SSE or None
        expires = getattr(settings, 'PRESIGNED_EXPIRES_SEC', 600)
        upload_url = generate_presigned_s3_put(
            key=key,
            content_type=content_type,
            content_length=content_length,
            expires=expires,
            sse='AES256' if (sse and sse.upper() in {'SSE-S3', 'AES256'}) else None,
        )
        if not upload_url:
            return Response({"ok": False, "reason": "presign_failed"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response({
            "uploadUrl": upload_url,
            "key": key,
            "publicUrl": public_cdn_url_for_key(key),
            "expiresIn": expires,
        })


class TutorCourseCoverPresignView(APIView):
    """Generate presigned PUT URL for a GroupCourse cover image (tutor only)."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'uploads_presign'

    def get_course(self, request, course_id):
        try:
            course = GroupCourse.objects.select_related("tutor").get(id=course_id)
        except GroupCourse.DoesNotExist:
            return None, Response(
                problem(404, "NOT_FOUND", detail="Course not found", request=request),
                status=404,
            )

        if course.tutor.user_id != request.user.id:
            return None, Response(
                problem(403, "FORBIDDEN", detail="Not your course", request=request),
                status=403,
            )

        return course, None

    @extend_schema(
        summary="Presign GroupCourse cover upload (tutor)",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string"},
                    "contentType": {"type": "string"},
                    "contentLength": {"type": "integer"},
                },
                "required": ["contentType", "contentLength"],
            }
        },
        responses={200: OpenApiResponse(description="Presigned upload URL with key and publicUrl")},
    )
    def post(self, request, course_id):
        course, error = self.get_course(request, course_id)
        if error:
            return error

        filename = (request.data.get("filename") or "").strip()
        content_type = (request.data.get("contentType") or "").strip()
        content_length = int(request.data.get("contentLength") or 0)

        if not content_type or content_length <= 0:
            return problem(
                400,
                "PRESIGN_INVALID",
                detail="contentType and contentLength are required",
                request=request,
            )

        if not content_type.startswith("image/"):
            return problem(415, "FILE_TYPE_UNSUPPORTED", detail=content_type, request=request)

        ext = ""
        if filename:
            _, ext = os.path.splitext(filename)
            ext = (ext or "").lower()
            if len(ext) > 12:
                ext = ""
        if not ext:
            if content_type == "image/jpeg":
                ext = ".jpg"
            elif content_type == "image/png":
                ext = ".png"
            elif content_type == "image/webp":
                ext = ".webp"
            else:
                ext = ".jpg"

        max_mb = 10
        if content_length > max_mb * 1024 * 1024:
            return problem(413, "FILE_TOO_LARGE", detail=f"Max size is {max_mb} MB", request=request)

        key = f"course-covers/{request.user.id}/{course.id}/{uuid.uuid4().hex}{ext}"
        sse = settings.AWS_SSE or None
        expires = getattr(settings, 'PRESIGNED_EXPIRES_SEC', 600)
        upload_url = generate_presigned_s3_put(
            key=key,
            content_type=content_type,
            content_length=content_length,
            expires=expires,
            sse='AES256' if (sse and sse.upper() in {'SSE-S3', 'AES256'}) else None,
        )
        if not upload_url:
            return Response({"ok": False, "reason": "presign_failed"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response({
            "uploadUrl": upload_url,
            "key": key,
            "publicUrl": public_cdn_url_for_key(key),
            "expiresIn": expires,
        })


class TutorCoursePublishView(APIView):
    """Publish a course and generate sessions (tutor only)."""

    permission_classes = [IsAuthenticated]

    def get_course(self, request, course_id):
        try:
            course = GroupCourse.objects.select_related("tutor").get(id=course_id)
        except GroupCourse.DoesNotExist:
            return None, problem(404, "NOT_FOUND", detail="Course not found", request=request)

        if course.tutor.user_id != request.user.id:
            return None, problem(403, "FORBIDDEN", detail="Not your course", request=request)

        return course, None

    def _publish_and_generate(self, request, course: GroupCourse):
        if not course.start_date:
            return problem(400, "NO_START_DATE", detail="Course must have a start date", request=request)

        if not course.schedules.exists():
            return problem(400, "NO_SCHEDULE", detail="Course must have at least one schedule", request=request)

        if course.status not in [GroupCourse.Status.DRAFT, GroupCourse.Status.PUBLISHED]:
            return problem(
                400,
                "INVALID_STATUS",
                detail=f"Cannot publish a course in status '{course.status}'.",
                request=request,
            )

        generator = CourseSessionGenerator(course)
        sessions = generator.generate_all_sessions()

        if course.status == GroupCourse.Status.DRAFT:
            course.status = GroupCourse.Status.PUBLISHED
            course.is_listed = True
            course.enrollment_closed = False
            course.save(update_fields=["status", "is_listed", "enrollment_closed", "updated_at"])
        else:
            # Ensure published courses become visible after re-publish call.
            if not course.is_listed:
                course.is_listed = True
                course.save(update_fields=["is_listed", "updated_at"])

        return Response({
            **GroupCourseDetailSerializer(course).data,
            "sessionsGenerated": len(sessions),
        })

    @extend_schema(
        summary="Publish course and generate sessions",
        responses={200: GroupCourseDetailSerializer},
    )
    def post(self, request, course_id):
        course, error = self.get_course(request, course_id)
        if error:
            return error

        return self._publish_and_generate(request, course)


class TutorCourseUnpublishView(APIView):
    """Hide a course from public browsing (tutor only)."""

    permission_classes = [IsAuthenticated]

    def get_course(self, request, course_id):
        try:
            course = GroupCourse.objects.select_related("tutor").get(id=course_id)
        except GroupCourse.DoesNotExist:
            return None, problem(404, "NOT_FOUND", detail="Course not found", request=request)

        if course.tutor.user_id != request.user.id:
            return None, problem(403, "FORBIDDEN", detail="Not your course", request=request)

        return course, None

    @extend_schema(
        summary="Unpublish course (hide from public)",
        responses={200: GroupCourseDetailSerializer},
    )
    def post(self, request, course_id):
        course, error = self.get_course(request, course_id)
        if error:
            return error

        if course.status in [GroupCourse.Status.ARCHIVED, GroupCourse.Status.CANCELED]:
            return problem(
                400,
                "INVALID_STATUS",
                detail=f"Cannot unpublish a course in status '{course.status}'.",
                request=request,
            )

        course.is_listed = False
        course.enrollment_closed = True
        course.save(update_fields=["is_listed", "enrollment_closed", "updated_at"])
        return Response(GroupCourseDetailSerializer(course).data)


class TutorCourseCloseEnrollmentView(APIView):
    """Close enrollment for a course (tutor only)."""

    permission_classes = [IsAuthenticated]

    def get_course(self, request, course_id):
        try:
            course = GroupCourse.objects.select_related("tutor").get(id=course_id)
        except GroupCourse.DoesNotExist:
            return None, problem(404, "NOT_FOUND", detail="Course not found", request=request)

        if course.tutor.user_id != request.user.id:
            return None, problem(403, "FORBIDDEN", detail="Not your course", request=request)

        return course, None

    @extend_schema(
        summary="Close enrollment for course",
        responses={200: GroupCourseDetailSerializer},
    )
    def post(self, request, course_id):
        course, error = self.get_course(request, course_id)
        if error:
            return error

        if course.status != GroupCourse.Status.PUBLISHED:
            return problem(
                400,
                "INVALID_STATUS",
                detail="Enrollment can only be closed for published courses.",
                request=request,
            )

        if course.enrollment_closed:
            return Response(GroupCourseDetailSerializer(course).data)

        course.enrollment_closed = True
        course.save(update_fields=["enrollment_closed", "updated_at"])
        return Response(GroupCourseDetailSerializer(course).data)


class TutorCourseOpenEnrollmentView(APIView):
    """Open enrollment for a course (tutor only)."""

    permission_classes = [IsAuthenticated]

    def get_course(self, request, course_id):
        try:
            course = GroupCourse.objects.select_related("tutor").get(id=course_id)
        except GroupCourse.DoesNotExist:
            return None, problem(404, "NOT_FOUND", detail="Course not found", request=request)

        if course.tutor.user_id != request.user.id:
            return None, problem(403, "FORBIDDEN", detail="Not your course", request=request)

        return course, None

    @extend_schema(
        summary="Open enrollment for course",
        responses={200: GroupCourseDetailSerializer},
    )
    def post(self, request, course_id):
        course, error = self.get_course(request, course_id)
        if error:
            return error

        if course.status != GroupCourse.Status.PUBLISHED:
            return problem(
                400,
                "INVALID_STATUS",
                detail="Enrollment can only be opened for published courses.",
                request=request,
            )

        if not course.is_listed:
            return problem(
                400,
                "COURSE_NOT_LISTED",
                detail="Course is not listed. Publish or list the course first.",
                request=request,
            )

        course.enrollment_closed = False
        course.save(update_fields=["enrollment_closed", "updated_at"])
        return Response(GroupCourseDetailSerializer(course).data)


class TutorCourseArchiveView(APIView):
    """Archive a course (tutor only)."""

    permission_classes = [IsAuthenticated]

    def get_course(self, request, course_id):
        try:
            course = GroupCourse.objects.select_related("tutor").get(id=course_id)
        except GroupCourse.DoesNotExist:
            return None, problem(404, "NOT_FOUND", detail="Course not found", request=request)

        if course.tutor.user_id != request.user.id:
            return None, problem(403, "FORBIDDEN", detail="Not your course", request=request)

        return course, None

    @extend_schema(
        summary="Archive course",
        responses={200: GroupCourseDetailSerializer},
    )
    def post(self, request, course_id):
        course, error = self.get_course(request, course_id)
        if error:
            return error

        blocking_statuses = [
            CourseSubscription.Status.PENDING,
            CourseSubscription.Status.TRIAL,
            CourseSubscription.Status.ACTIVE,
            CourseSubscription.Status.PAUSED,
        ]
        if course.subscriptions.filter(status__in=blocking_statuses).exists():
            return problem(
                409,
                "COURSE_HAS_ACTIVE_SUBSCRIPTIONS",
                detail="Cannot archive a course with active subscriptions.",
                request=request,
            )

        course.status = GroupCourse.Status.ARCHIVED
        course.is_listed = False
        course.enrollment_closed = True
        course.save(update_fields=["status", "is_listed", "enrollment_closed", "updated_at"])
        return Response(GroupCourseDetailSerializer(course).data)


# ============================================================================
# Student Subscription
# ============================================================================

class SubscribeView(APIView):
    """
    Subscribe to a course.
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Subscribe to a group course",
        request=SubscribeSerializer,
        responses={201: CourseSubscriptionSerializer},
    )
    def post(self, request):
        serializer = SubscribeSerializer(
            data=request.data,
            context={"request": request},
        )
        if not serializer.is_valid():
            errors = serializer.errors
            detail = "Validation error"
            code = "VALIDATION_ERROR"

            course_errors = errors.get("courseId")
            if course_errors:
                detail = str(course_errors[0])
                normalized = detail.lower()
                if "not found" in normalized:
                    code = "COURSE_NOT_FOUND"
                elif "already subscribed" in normalized:
                    code = "ALREADY_ENROLLED"
                elif "enrollment is not open" in normalized:
                    code = "ENROLLMENT_CLOSED"

            return problem(
                400,
                code,
                detail=detail,
                fields=errors,
                request=request,
            )

        course = GroupCourse.objects.get(id=serializer.validated_data["courseId"])
        
        subscription = SubscriptionService.create_subscription(
            course=course,
            student=request.user,
        )

        create_in_app_notification(
            user_id=request.user.id,
            notif_type="subscription.created",
            title_key="NOTIF_SUBSCRIPTION_CREATED_TITLE",
            body_key="NOTIF_SUBSCRIPTION_CREATED_BODY",
            payload={
                "title": "Obuna yaratildi",
                "subscriptionId": str(subscription.id),
                "courseId": str(course.id),
                "courseTitle": course.title,
            },
        )
        create_in_app_notification(
            user_id=course.tutor.user_id,
            notif_type="subscription.new_student",
            title_key="NOTIF_SUBSCRIPTION_NEW_STUDENT_TITLE",
            body_key="NOTIF_SUBSCRIPTION_NEW_STUDENT_BODY",
            payload={
                "title": "Yangi o'quvchi obuna bo'ldi",
                "subscriptionId": str(subscription.id),
                "courseId": str(course.id),
                "courseTitle": course.title,
                "studentId": request.user.id,
            },
        )

        return Response(
            CourseSubscriptionSerializer(subscription).data,
            status=201,
        )


class MySubscriptionsView(APIView):
    """
    List student's subscriptions.
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List my course subscriptions",
        responses={200: MySubscriptionsOutSerializer},
    )
    def get(self, request):
        subscriptions = CourseSubscription.objects.filter(
            student=request.user
        ).select_related("course", "course__tutor").order_by("-created_at")

        # Separate active and past
        active = [s for s in subscriptions if s.status in [
            CourseSubscription.Status.ACTIVE,
            CourseSubscription.Status.TRIAL,
            CourseSubscription.Status.PENDING,
            CourseSubscription.Status.PAUSED,
        ]]
        past = [s for s in subscriptions if s.status in [
            CourseSubscription.Status.CANCELED,
            CourseSubscription.Status.COMPLETED,
            CourseSubscription.Status.EXPIRED,
        ]]

        return Response(
            {
                "items": {
                    "active": CourseSubscriptionSerializer(active, many=True).data,
                    "past": CourseSubscriptionSerializer(past, many=True).data,
                }
            }
        )


class SubscriptionDetailView(APIView):
    """
    Subscription details and management.
    """
    permission_classes = [IsAuthenticated]

    def get_subscription(self, request, subscription_id):
        try:
            subscription = CourseSubscription.objects.select_related(
                "course", "course__tutor"
            ).get(id=subscription_id, student=request.user)
            return subscription, None
        except CourseSubscription.DoesNotExist:
            return None, problem(404, "NOT_FOUND", detail="Subscription not found", request=request)

    @extend_schema(
        summary="Get subscription details",
        responses={200: CourseSubscriptionSerializer},
    )
    def get(self, request, subscription_id):
        subscription, error = self.get_subscription(request, subscription_id)
        if error:
            return error

        # Include payments
        payments = subscription.payments.order_by("-billing_month")

        return Response({
            **CourseSubscriptionSerializer(subscription).data,
            "payments": SubscriptionPaymentSerializer(payments, many=True).data,
        })

    @extend_schema(
        summary="Cancel subscription",
        request=CancelSubscriptionSerializer,
        responses={200: CourseSubscriptionSerializer},
    )
    def delete(self, request, subscription_id):
        subscription, error = self.get_subscription(request, subscription_id)
        if error:
            return error

        if subscription.status not in [
            CourseSubscription.Status.ACTIVE,
            CourseSubscription.Status.TRIAL,
            CourseSubscription.Status.PAUSED,
        ]:
            return problem(400, "INVALID_STATUS", detail="Cannot cancel this subscription", request=request)

        serializer = CancelSubscriptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        SubscriptionService.cancel_subscription(
            subscription=subscription,
            reason=serializer.validated_data.get("reason", ""),
            immediate=serializer.validated_data.get("immediate", False),
        )

        create_in_app_notification(
            user_id=request.user.id,
            notif_type="subscription.canceled",
            title_key="NOTIF_SUBSCRIPTION_CANCELED_TITLE",
            body_key="NOTIF_SUBSCRIPTION_CANCELED_BODY",
            payload={
                "title": "Obuna bekor qilindi",
                "subscriptionId": str(subscription.id),
                "courseId": str(subscription.course_id),
            },
        )
        create_in_app_notification(
            user_id=subscription.course.tutor.user_id,
            notif_type="subscription.student_canceled",
            title_key="NOTIF_SUBSCRIPTION_STUDENT_CANCELED_TITLE",
            body_key="NOTIF_SUBSCRIPTION_STUDENT_CANCELED_BODY",
            payload={
                "title": "O'quvchi obunani bekor qildi",
                "subscriptionId": str(subscription.id),
                "courseId": str(subscription.course_id),
                "studentId": request.user.id,
            },
        )

        subscription.refresh_from_db()
        return Response(CourseSubscriptionSerializer(subscription).data)


# ============================================================================
# Session Views
# ============================================================================

class CourseSessionsView(APIView):
    """
    List sessions for a course.
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List course sessions",
        responses={200: CourseSessionListSerializer(many=True)},
    )
    def get(self, request, course_id):
        try:
            course = GroupCourse.objects.get(id=course_id)
        except GroupCourse.DoesNotExist:
            return problem(404, "NOT_FOUND", detail="Course not found", request=request)

        # Check access (tutor or subscribed student)
        is_tutor = course.tutor.user_id == request.user.id
        is_student = CourseSubscription.objects.filter(
            course=course,
            student=request.user,
            status__in=[
                CourseSubscription.Status.ACTIVE,
                CourseSubscription.Status.TRIAL,
            ],
        ).exists()

        if not is_tutor and not is_student:
            return problem(403, "FORBIDDEN", detail="Access denied", request=request)

        # Filter options
        upcoming_only = request.GET.get("upcoming", "false").lower() == "true"
        
        sessions = course.sessions.all()
        if upcoming_only:
            sessions = sessions.filter(start_at__gte=timezone.now())

        sessions = sessions.order_by("start_at")

        return Response({
            "items": CourseSessionListSerializer(sessions, many=True).data,
        })





# ============================================================================
# Tutor Session Management
# ============================================================================

class TutorSessionsView(APIView):
    """
    Tutor's upcoming sessions across all courses.
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List tutor's upcoming sessions",
        responses={200: CourseSessionDetailSerializer(many=True)},
    )
    def get(self, request):
        try:
            tutor = TutorProfile.objects.get(user=request.user)
        except TutorProfile.DoesNotExist:
            return problem(403, "NOT_TUTOR", detail="Not a tutor", request=request)

        # Handle 'from' parameter (Python keyword conflict)
        query_data = request.GET.copy()
        if "from" in query_data and "from_" not in query_data:
            query_data["from_"] = query_data.get("from")
            query_data.pop("from", None)
        
        qs = TutorSessionsQuerySerializer(data=query_data)
        qs.is_valid(raise_exception=True)

        from_date = qs.validated_data.get("from")
        to_date = qs.validated_data.get("to")

        limit = qs.validated_data.get("limit", 20)
        page = qs.validated_data.get("page", 1)
        offset = qs.validated_data.get("offset")
        if offset is None:
            offset = (page - 1) * limit

        from zoneinfo import ZoneInfo
        tz_name = (request.headers.get("X-Timezone") or "").strip() or (tutor.timezone or "UTC")
        try:
            tzinfo = ZoneInfo(tz_name)
        except Exception:
            tz_name = "UTC"
            tzinfo = ZoneInfo("UTC")

        now_local = timezone.now().astimezone(tzinfo)
        if not from_date:
            from_date = now_local.date()
        if not to_date:
            to_date = from_date + timezone.timedelta(days=7)

        if to_date < from_date:
            return problem(400, "INVALID_DATE_RANGE", detail="to must be >= from", request=request)

        start_local = timezone.datetime.combine(from_date, timezone.datetime.min.time(), tzinfo=tzinfo)
        end_local = timezone.datetime.combine(to_date, timezone.datetime.min.time(), tzinfo=tzinfo) + timezone.timedelta(days=1)
        start_utc = start_local.astimezone(ZoneInfo("UTC"))
        end_utc = end_local.astimezone(ZoneInfo("UTC"))

        base_qs = CourseSession.objects.filter(
            course__tutor=tutor,
            start_at__gte=start_utc,
            start_at__lt=end_utc,
        ).select_related("course").order_by("start_at")

        total = base_qs.count()
        items = base_qs[offset:offset + limit]

        return Response({
            "items": CourseSessionDetailSerializer(items, many=True).data,
            "total": total,
            "limit": limit,
            "page": page,
            "offset": offset,
            "hasMore": (offset + limit) < total,
            "timezone": tz_name,
            "range": {"from": str(from_date), "to": str(to_date)},
        })


class StartSessionView(APIView):
    """
    Tutor starts a session (marks as LIVE).
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Start session (tutor only)",
        responses={200: CourseSessionDetailSerializer},
    )
    def post(self, request, session_id):
        try:
            session = CourseSession.objects.select_related("course__tutor").get(id=session_id)
        except CourseSession.DoesNotExist:
            return problem(404, "NOT_FOUND", detail="Session not found", request=request)

        if session.course.tutor.user_id != request.user.id:
            return problem(403, "FORBIDDEN", detail="Not your session", request=request)

        if session.status != CourseSession.Status.SCHEDULED:
            return problem(
                400,
                "INVALID_STATUS",
                detail=f"Cannot start a session in status '{session.status}'.",
                request=request,
            )

        now = timezone.now()
        start_window = session.start_at - timedelta(minutes=10)
        if now < start_window:
            return problem(
                400,
                "TOO_EARLY",
                detail="Session can only be started within 10 minutes before start time.",
                request=request,
            )

        if now > session.end_at:
            return problem(
                400,
                "TOO_LATE",
                detail="Session end time has already passed.",
                request=request,
            )

        session.status = CourseSession.Status.LIVE
        session.save(update_fields=["status", "updated_at"])

        # Update classroom status
        try:
            classroom = session.classroom
            classroom.status = GroupClassroom.Status.LIVE
            classroom.save(update_fields=["status", "updated_at"])
        except GroupClassroom.DoesNotExist:
            pass

        return Response(CourseSessionDetailSerializer(session).data)


class EndSessionView(APIView):
    """
    Tutor ends a session (marks as COMPLETED).
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="End session (tutor only)",
        responses={200: CourseSessionDetailSerializer},
    )
    def post(self, request, session_id):
        try:
            session = CourseSession.objects.select_related("course__tutor").get(id=session_id)
        except CourseSession.DoesNotExist:
            return problem(404, "NOT_FOUND", detail="Session not found", request=request)

        if session.course.tutor.user_id != request.user.id:
            return problem(403, "FORBIDDEN", detail="Not your session", request=request)

        if session.status != CourseSession.Status.LIVE:
            return problem(
                400,
                "INVALID_STATUS",
                detail=f"Cannot end a session in status '{session.status}'.",
                request=request,
            )

        session.status = CourseSession.Status.COMPLETED
        session.save(update_fields=["status", "updated_at"])

        # Update classroom status
        try:
            classroom = session.classroom
            classroom.status = GroupClassroom.Status.ENDED
            classroom.save(update_fields=["status", "updated_at"])
        except GroupClassroom.DoesNotExist:
            pass

        # Mark absent students
        SessionParticipant.objects.filter(
            session=session,
            status=SessionParticipant.Status.REGISTERED,
        ).update(status=SessionParticipant.Status.ABSENT)

        return Response(CourseSessionDetailSerializer(session).data)


class LessonJoinView(APIView):
    """Issue Jitsi JWT for a specific lesson (CourseSession)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Join lesson (Jitsi JWT)",
        description="Checks lesson access (tutor or enrolled student) and returns a backend-issued Jitsi JWT.",
        request=None,
        responses={200: LessonJoinSerializer},
    )
    def post(self, request, session_id):
        try:
            session = CourseSession.objects.select_related("course__tutor").get(id=session_id)
        except CourseSession.DoesNotExist:
            return problem(404, "NOT_FOUND", detail="Lesson not found", request=request)

        is_tutor = session.course.tutor.user_id == request.user.id

        can_join, reason = SessionAccessService.can_join_session(request.user, session)
        if not can_join:
            if reason == "no_active_subscription":
                return problem(403, "FORBIDDEN", detail="You are not enrolled in this course.", request=request)
            if reason == "too_early":
                return problem(400, "TOO_EARLY", detail="Join is not open yet.", request=request)
            if reason == "session_ended":
                return problem(400, "SESSION_ENDED", detail="Session end time has passed.", request=request)
            return problem(403, "FORBIDDEN", detail="Forbidden", request=request)

        moderator = is_tutor
        room = f"lesson_{session.id}"

        buffer_hours = getattr(settings, "JITSI_JWT_BUFFER_HOURS", 2)
        exp = session.end_at + timedelta(hours=buffer_hours)
        if exp <= timezone.now():
            exp = timezone.now() + timedelta(hours=buffer_hours)

        try:
            token = generate_jitsi_jwt(user=request.user, room=room, exp=exp, moderator=moderator)
        except RuntimeError as e:
            return problem(500, "JITSI_CONFIG_MISSING", detail=str(e), request=request)

        return Response({"room": room, "token": token})


# ============================================================================
# Subscription Payment (FreedomPay)
# ============================================================================

class SubscriptionCheckoutView(APIView):
    """
    Generate FreedomPay checkout URL for a subscription payment.
    Student calls this after subscribing to initiate payment.
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Checkout subscription payment (FreedomPay)",
        description="Returns paymentId and redirectUrl for FreedomPay checkout.",
        responses={
            200: {
                "type": "object",
                "properties": {
                    "paymentId": {"type": "string", "format": "uuid"},
                    "redirectUrl": {"type": "string", "format": "uri"},
                },
            },
        },
    )
    def post(self, request, subscription_id):
        # Get subscription
        try:
            subscription = CourseSubscription.objects.select_related("course").get(
                id=subscription_id,
                student=request.user,
            )
        except CourseSubscription.DoesNotExist:
            return problem(404, "NOT_FOUND", detail="Subscription not found", request=request)

        # Check subscription status - only PENDING subscriptions can checkout
        if subscription.status not in [
            CourseSubscription.Status.PENDING,
            CourseSubscription.Status.PAUSED,  # Allow paused (overdue) to pay
        ]:
            return problem(
                409,
                "INVALID_STATE",
                detail=f"Cannot checkout subscription in status '{subscription.status}'.",
                request=request,
            )

        # Get pending payment for current period
        payment = subscription.payments.filter(
            status=SubscriptionPayment.Status.PENDING,
        ).order_by("-billing_month").first()

        if not payment:
            return problem(400, "NO_PENDING_PAYMENT", detail="No pending payment", request=request)

        # Update payment status to processing
        payment.status = SubscriptionPayment.Status.PROCESSING
        payment.provider = "freedompay"
        payment.save(update_fields=["status", "provider", "updated_at"])

        # Build FreedomPay redirect URL
        base = getattr(settings, "FREEDOMPAY_CHECKOUT_BASE_URL", "").strip()
        if not base:
            return problem(500, "FREEDOMPAY_NOT_CONFIGURED", detail="Payment not configured", request=request)

        redirect_url = f"{base.rstrip('/')}/{payment.id}"

        return Response({
            "paymentId": str(payment.id),
            "subscriptionId": str(subscription.id),
            "amount": payment.amount_uzs,
            "currency": "UZS",
            "redirectUrl": redirect_url,
        })


class SubscriptionPaymentWebhookView(APIView):
    """
    FreedomPay webhook for subscription payments.
    Called by FreedomPay after payment success/failure.
    """
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Subscription payment webhook (FreedomPay)",
        description="Handle FreedomPay callback. Activates subscription on success.",
        request={
            "type": "object",
            "properties": {
                "paymentId": {"type": "string", "format": "uuid"},
                "success": {"type": "boolean"},
                "providerRef": {"type": "string"},
            },
            "required": ["paymentId", "success"],
        },
        responses={200: {"type": "object"}},
    )
    def post(self, request):
        payload = request.data or {}
        payment_id = payload.get("paymentId")
        success = bool(payload.get("success"))
        provider_ref = payload.get("providerRef", "")

        if not payment_id:
            raise ValidationError({"code": "VALIDATION_ERROR", "paymentId": ["This field is required."]})

        # Import and call the Celery task synchronously for webhook
        from .tasks import process_payment_webhook

        status_str = "paid" if success else "failed"
        result = process_payment_webhook(
            payment_id=str(payment_id),
            provider_ref=str(provider_ref),
            status=status_str,
        )

        if "error" in result:
            return problem(404, "NOT_FOUND", detail=result["error"], request=request)

        return Response({
            "ok": True,
            "paymentId": payment_id,
            "status": result.get("status", status_str),
            "subscriptionStatus": result.get("subscription_status"),
        })
