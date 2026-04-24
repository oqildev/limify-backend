from django.db import transaction
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework import status
from core.response import paginated_response, list_response
from django.contrib.auth.base_user import AbstractBaseUser
from django.shortcuts import get_object_or_404

from .models import TutorProfile, TutorQualification, TutorVideoIntro
from .serializers import (
    TutorProfileBasicSerializer,
    TutorQualificationSerializer,
    ProfileScreenSerializer,
    TutorProfileOutSerializer,
    AvatarUpdateSerializer,
    VideoIntroSerializer,
    VideoIntroUpdateSerializer,
    TeachingTagsSerializer,
    QualDocSerializer,
    PublicPreviewSerializer,
    public_preview,
    TutorSearchCursorSerializer,
    TutorSearchOutSerializer,
    TutorSearchItemSerializer,
)
from drf_spectacular.utils import extend_schema
from drf_spectacular.types import OpenApiTypes
from .services import compute_completeness, emit_profile_updated, sanitize_text, contains_profanity
from .services import search_tutors
from django.conf import settings
from core.problem import problem
from django.utils.dateparse import parse_datetime
from authapp.models import AuditLog
from dashboard.permissions import IsTutor
from authapp.throttles import TutorProfilePatchThrottle, TutorAssetPostThrottle
from booking.models import Booking
from catalog.models import Subject
from .presence import set_online, set_offline, is_online, last_seen
from django.core.cache import cache
from django.db.models import Avg, Count, Q
from reviews.models import Review
from .models import TutorResource
from base64 import b64decode, b64encode
import json
from django.utils.dateparse import parse_datetime as _parse_dt
from core.storage import public_cdn_url_for_key
from courses.models import CourseSubscription


class EnsureTutorProfileMixin:
    def ensure_profile(self, user: AbstractBaseUser) -> TutorProfile:
        tp, _ = TutorProfile.objects.get_or_create(user=user)
        return tp


class TutorProfileBasicView(APIView, EnsureTutorProfileMixin):
    permission_classes = [IsTutor]
    throttle_classes = [TutorProfilePatchThrottle]

    @transaction.atomic
    @extend_schema(request=TutorProfileBasicSerializer, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request):
        tp = self.ensure_profile(request.user)
        # Optimistic concurrency via If-Match: <timestamp iso>
        if_match = request.headers.get("If-Match")
        if if_match:
            try:
                ts = parse_datetime(if_match)
                if not ts or abs((tp.updated_at - ts).total_seconds()) > 1e-6:
                    return Response({
                        "type": "https://api.limify.uz/errors/conflict",
                        "title": "Version conflict",
                        "status": 409,
                        "detail": "Profile was updated by another session.",
                        "code": "VERSION_CONFLICT",
                    }, status=409)
            except Exception:
                pass
        # Sanitize inputs where necessary
        data = request.data.copy()
        if "bio" in data:
            data["bio"] = sanitize_text(data.get("bio") or "")
            if contains_profanity(data["bio"]):
                return Response({
                    "type": "https://api.limify.uz/errors/profanity",
                    "title": "Inappropriate content",
                    "status": 422,
                    "detail": "Bio contains inappropriate language.",
                    "code": "CONTENT_PROFANE",
                    "fields": {"bio": ["Profanity detected"]},
                }, status=422)
            s = TutorProfileBasicSerializer(tp, data=data, partial=True, context={"request": request})
        try:
            s.is_valid(raise_exception=True)
        except Exception as e:
            # Map duplicate email to 409 if present
            if isinstance(e, Exception) and hasattr(s, 'errors') and 'email' in s.errors:
                if any('already in use' in str(err).lower() for err in s.errors['email']):
                    return Response({
                        "type": "https://api.limify.uz/errors/email-taken",
                        "title": "Email already in use",
                        "status": 409,
                        "detail": "Email already in use",
                        "code": "EMAIL_TAKEN",
                        "fields": {"email": s.errors['email']},
                    }, status=409)
            raise
        s.save()
        emit_profile_updated(tp.user_id, "profile_basic_updated")
        AuditLog.write("tutor.profile_basic.updated", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id))

        # User.email bilan sync (agar user.email bo'sh bo'lsa)
        new_email = s.validated_data.get("email")
        if new_email and not request.user.email:
            # double-check uniqueness before saving
            from django.contrib.auth import get_user_model
            User = get_user_model()
            if User.objects.filter(email__iexact=new_email).exclude(id=request.user.id).exists():
                return Response({
                    "type": "https://api.limify.uz/errors/email-taken",
                    "title": "Email already in use",
                    "status": 409,
                    "detail": "Email already in use",
                    "code": "EMAIL_TAKEN",
                    "fields": {"email": ["Email already in use"]},
                }, status=409)
            request.user.email = new_email
            request.user.save(update_fields=["email"])

        # Keep User.name fields in sync with TutorProfile.
        # (Frontend response uses user.first_name/last_name.)
        user_name_updates = []
        # If client explicitly patched names, use validated_data.
        if "first_name" in s.validated_data:
            request.user.first_name = s.validated_data.get("first_name") or ""
            user_name_updates.append("first_name")
        if "last_name" in s.validated_data:
            request.user.last_name = s.validated_data.get("last_name") or ""
            user_name_updates.append("last_name")
        # If user fields are still empty but profile has them, backfill.
        if not request.user.first_name and tp.first_name:
            request.user.first_name = tp.first_name
            if "first_name" not in user_name_updates:
                user_name_updates.append("first_name")
        if not request.user.last_name and tp.last_name:
            request.user.last_name = tp.last_name
            if "last_name" not in user_name_updates:
                user_name_updates.append("last_name")
        if user_name_updates:
            request.user.save(update_fields=user_name_updates)
        # Enriched response: include user meta & dynamic next route
        user = request.user
        full_name = f"{user.first_name} {user.last_name}".strip() or user.phone
        # Next-step routing should be deterministic and NOT depend on whether the
        # phone number was registered earlier. Base it on tutor profile lifecycle.
        # Auto-submit is handled in qualification PATCH (see TutorQualificationView).
        if tp.status == "approved":
            next_step = "teacher-dashboard"
        elif tp.status == "under_review":
            next_step = "review"
        elif tp.status == "rejected":
            next_step = "profile_basic"
        else:
            next_step = "qualification" if tp.is_basic_complete() else "profile_basic"
        return Response({
            "ok": True,
            "user": {
                "id": user.id,
                "firstName": user.first_name or "",
                "lastName": user.last_name or "",
                "fullName": full_name,
                "primaryRole": "tutor",
                "createdAt": user.date_joined.isoformat(),
            },
            "role": "tutor",
            "next": next_step if next_step != "teacher-dashboard" else "/teacher-dashboard",
        })


class TutorQualificationView(APIView, EnsureTutorProfileMixin):
    permission_classes = [IsTutor]

    @transaction.atomic
    @extend_schema(request=TutorQualificationSerializer, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request):
        tp = self.ensure_profile(request.user)
        if not tp.is_basic_complete():
            return Response({
                "type": "https://api.limify.uz/errors/step-order",
                "title": "Step order violation",
                "status": 409,
                "detail": "Basic profiling tugallanmaguncha qualificationni yangilash mumkin emas.",
                "code": "ONBOARDING_STEP_ORDER",
                "next": "profile_basic",
            }, status=409)
        s = TutorQualificationSerializer(tp, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        AuditLog.write("tutor.qualification.updated", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id))
        # Auto-submit: if both sections complete and not yet under_review/approved
        if tp.is_basic_complete() and tp.is_qualification_complete():
            if tp.status == "draft":
                tp.status = "under_review"
                tp.save(update_fields=["status", "updated_at"])
                AuditLog.write("tutor.auto_submit", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id))
            if tp.status == "approved":
                next_step = "teacher-dashboard"
            else:
                # under_review (or still draft if auto-submit race failed) -> review page
                next_step = "review"
        else:
            next_step = "qualification"
        user = request.user
        full_name = f"{user.first_name} {user.last_name}".strip() or user.phone
        # If approved we consider completed; if under_review not completed yet
        completed = tp.status == "approved"
        # Unified enriched response
        return Response({
            "ok": True,
            "status": tp.status,
            "user": {
                "id": user.id,
                "firstName": user.first_name or "",
                "lastName": user.last_name or "",
                "fullName": full_name,
                "primaryRole": "tutor",
                "createdAt": user.date_joined.isoformat(),
            },
            "role": "tutor",
            "next": ("/teacher-dashboard" if next_step == "teacher-dashboard" else next_step),
            "completed": completed,
        })


class TutorMyStudentsView(APIView):
    permission_classes = [IsTutor]

    @extend_schema(
        summary="List tutor's students for direct chat",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        q = (request.GET.get("q") or "").strip()
        try:
            limit = int(request.GET.get("limit") or 200)
        except ValueError:
            return Response({"detail": "Invalid limit", "code": "INVALID_LIMIT"}, status=400)
        limit = max(1, min(limit, 500))

        subscriptions = (
            CourseSubscription.objects
            .filter(
                course__tutor__user_id=request.user.id,
                status__in=[
                    CourseSubscription.Status.ACTIVE,
                    CourseSubscription.Status.TRIAL,
                ],
            )
            .select_related("student", "student__student_profile")
            .order_by("-updated_at", "-created_at")
        )

        if q:
            subscriptions = subscriptions.filter(
                Q(student__first_name__icontains=q)
                | Q(student__last_name__icontains=q)
                | Q(student__phone__icontains=q)
            )

        items = []
        seen_student_ids: set[int] = set()
        for sub in subscriptions:
            student = sub.student
            if student.id in seen_student_ids:
                continue
            seen_student_ids.add(student.id)

            profile = getattr(student, "student_profile", None)
            avatar_url = (getattr(profile, "avatar_url", None) or getattr(student, "avatar_url", None))
            items.append(
                {
                    "id": student.id,
                    "firstName": student.first_name,
                    "lastName": student.last_name,
                    "fullName": f"{student.first_name} {student.last_name}".strip(),
                    "phone": student.phone,
                    "avatarUrl": avatar_url,
                }
            )
            if len(items) >= limit:
                break

        return list_response(items=items, total=len(items))


## Removed TutorSubmitView: auto-submission now handled in qualification patch


class TutorProfileScreenView(APIView, EnsureTutorProfileMixin):
    permission_classes = [IsTutor]

    @extend_schema(responses={200: ProfileScreenSerializer})
    def get(self, request):
        tp = self.ensure_profile(request.user)
        video = getattr(tp, "video_intro", None)

        # Monthly courses are the only teaching products now.
        try:
            from courses.models import GroupCourse
            from courses.serializers import GroupCourseListSerializer
            courses_qs = tp.group_courses.filter(
                status__in=[
                    GroupCourse.Status.DRAFT,
                    GroupCourse.Status.PUBLISHED,
                    GroupCourse.Status.FULL,
                    GroupCourse.Status.IN_PROGRESS,
                    GroupCourse.Status.COMPLETED,
                    GroupCourse.Status.ARCHIVED,
                    GroupCourse.Status.CANCELED,
                ]
            ).select_related("subject").prefetch_related("schedules").order_by("-created_at")
            courses_items = GroupCourseListSerializer(courses_qs, many=True).data
        except Exception:
            courses_items = []

        data = {
            "profile": TutorProfileOutSerializer(tp).data,
            "videoIntro": VideoIntroSerializer(video).data if video else {"status": "empty", "url": None, "duration_sec": None},
            "subjects": {
                "offers": [],
                "courses": courses_items,
                "examTags": tp.exam_tags,
                "levelTags": tp.level_tags,
                "subjectsCatalog": [{"slug": s.slug, "name": s.name, "levelScheme": s.level_scheme} for s in Subject.objects.all().order_by("name")],
            },
            "qualDocs": QualDocSerializer(tp.qual_docs.all(), many=True).data,
            "completeness": compute_completeness(tp),
            "publicPreview": public_preview(tp),
        }
        return Response(data)


class TutorProfileMeView(APIView, EnsureTutorProfileMixin):
    permission_classes = [IsTutor]

    @extend_schema(responses={200: TutorProfileOutSerializer})
    def get(self, request):
        tp = self.ensure_profile(request.user)
        return Response(TutorProfileOutSerializer(tp).data)

    @transaction.atomic
    @extend_schema(request=TutorProfileBasicSerializer, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request):
        # reuse existing logic (email uniqueness mapping)
        return TutorProfileBasicView().patch(request)


class TutorAvatarUpdateView(APIView, EnsureTutorProfileMixin):
    permission_classes = [IsTutor]
    throttle_classes = [TutorAssetPostThrottle]

    @transaction.atomic
    @extend_schema(request=AvatarUpdateSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        tp = self.ensure_profile(request.user)
        s = AvatarUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        asset_id = (s.validated_data.get("assetId") or "").strip()
        key = (s.validated_data.get("key") or "").strip()
        url = (s.validated_data.get("url") or "").strip()

        if key:
            expected_prefix = f"avatars/{request.user.id}/"
            if not key.startswith(expected_prefix):
                return Response({
                    "type": "https://api.limify.uz/errors/presign-key",
                    "title": "Forbidden key",
                    "status": 403,
                    "detail": "Avatar key must be under your own avatars/ prefix",
                    "code": "PRESIGN_KEY_FORBIDDEN",
                    "fields": {"key": ["invalid_prefix"]},
                }, status=403)
            url = public_cdn_url_for_key(key) or ""
            if not url:
                return Response({
                    "type": "https://api.limify.uz/errors/public-url",
                    "title": "Public URL unavailable",
                    "status": 500,
                    "detail": "Unable to build public URL for uploaded key",
                    "code": "PUBLIC_URL_UNAVAILABLE",
                }, status=500)
            tp.avatar_asset_id = ""
            tp.avatar_url = url
            tp.save(update_fields=["avatar_asset_id", "avatar_url", "updated_at"])
            emit_profile_updated(tp.user_id, "avatar_updated", {"key": key, "avatarUrl": tp.avatar_url})
            AuditLog.write("tutor.avatar.updated", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id), meta={"key": key})
            return Response({"ok": True, "avatarUrl": tp.avatar_url})

        if url:
            # Minimal validation: enforce CDN domain if configured
            cdn_domain = (getattr(settings, "AWS_S3_CUSTOM_DOMAIN", "") or "").strip()
            if cdn_domain and cdn_domain not in url:
                return Response({
                    "type": "https://api.limify.uz/errors/url-invalid",
                    "title": "Invalid url",
                    "status": 422,
                    "detail": "URL must be on configured CDN domain",
                    "code": "URL_INVALID",
                    "fields": {"url": ["invalid_domain"]},
                }, status=422)
            tp.avatar_asset_id = ""
            tp.avatar_url = url
            tp.save(update_fields=["avatar_asset_id", "avatar_url", "updated_at"])
            emit_profile_updated(tp.user_id, "avatar_updated", {"avatarUrl": tp.avatar_url})
            AuditLog.write("tutor.avatar.updated", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id), meta={"url": url})
            return Response({"ok": True, "avatarUrl": tp.avatar_url})

        # Legacy assetId flow
        import re
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", asset_id or ""):
            return Response({
                "type": "https://api.limify.uz/errors/asset-invalid",
                "title": "Invalid asset",
                "status": 422,
                "detail": "Asset identifier is invalid.",
                "code": "ASSET_INVALID",
                "fields": {"assetId": ["Invalid format"]},
            }, status=422)
        tp.avatar_asset_id = asset_id
        cdn_base = getattr(settings, "ASSETS_CDN_BASE", "https://cdn.example.com")
        tp.avatar_url = f"{cdn_base}/assets/{asset_id}"
        tp.save(update_fields=["avatar_asset_id", "avatar_url", "updated_at"])
        emit_profile_updated(tp.user_id, "avatar_updated", {"assetId": asset_id})
        AuditLog.write("tutor.avatar.updated", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id), meta={"assetId": asset_id})
        return Response({"ok": True, "avatarUrl": tp.avatar_url})


class TutorVideoIntroView(APIView, EnsureTutorProfileMixin):
    permission_classes = [IsTutor]
    throttle_classes = [TutorAssetPostThrottle]

    @extend_schema(responses={200: VideoIntroSerializer})
    def get(self, request):
        tp = self.ensure_profile(request.user)
        vi, _ = TutorVideoIntro.objects.get_or_create(tutor=tp)
        return Response(VideoIntroSerializer(vi).data)

    @transaction.atomic
    @extend_schema(request=VideoIntroUpdateSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        tp = self.ensure_profile(request.user)
        s = VideoIntroUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        vi, _ = TutorVideoIntro.objects.get_or_create(tutor=tp)
        asset_id = (s.validated_data.get("assetId") or "").strip()
        key = (s.validated_data.get("key") or "").strip()
        url = (s.validated_data.get("url") or "").strip()

        if key:
            expected_prefix = f"intro-videos/{request.user.id}/"
            if not key.startswith(expected_prefix):
                return Response({
                    "type": "https://api.limify.uz/errors/presign-key",
                    "title": "Forbidden key",
                    "status": 403,
                    "detail": "Intro video key must be under your own intro-videos/ prefix",
                    "code": "PRESIGN_KEY_FORBIDDEN",
                    "fields": {"key": ["invalid_prefix"]},
                }, status=403)
            url = public_cdn_url_for_key(key)
            vi.asset_id = ""
            vi.status = "ready"
            vi.url = url
            vi.duration_sec = None
            vi.thumb_url = ""
            vi.error_code = ""
            vi.save()
            emit_profile_updated(tp.user_id, "video_intro_updated", {"key": key, "status": vi.status, "url": vi.url})
            AuditLog.write("tutor.video_intro.updated", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id), meta={"key": key})
            return Response({"ok": True, "status": vi.status, "url": vi.url})

        if url:
            cdn_domain = (getattr(settings, "AWS_S3_CUSTOM_DOMAIN", "") or "").strip()
            if cdn_domain and cdn_domain not in url:
                return Response({
                    "type": "https://api.limify.uz/errors/url-invalid",
                    "title": "Invalid url",
                    "status": 422,
                    "detail": "URL must be on configured CDN domain",
                    "code": "URL_INVALID",
                    "fields": {"url": ["invalid_domain"]},
                }, status=422)
            vi.asset_id = ""
            vi.status = "ready"
            vi.url = url
            vi.duration_sec = None
            vi.thumb_url = ""
            vi.error_code = ""
            vi.save()
            emit_profile_updated(tp.user_id, "video_intro_updated", {"status": vi.status, "url": vi.url})
            AuditLog.write("tutor.video_intro.updated", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id), meta={"url": url})
            return Response({"ok": True, "status": vi.status, "url": vi.url})

        import re
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", asset_id or ""):
            return Response({
                "type": "https://api.limify.uz/errors/asset-invalid",
                "title": "Invalid asset",
                "status": 422,
                "detail": "Asset identifier is invalid.",
                "code": "ASSET_INVALID",
                "fields": {"assetId": ["Invalid format"]},
            }, status=422)
        vi.asset_id = asset_id
        vi.status = "processing"
        vi.url = ""
        vi.duration_sec = None
        vi.thumb_url = ""
        vi.error_code = ""
        vi.save()
        emit_profile_updated(tp.user_id, "video_intro_updated", {"assetId": vi.asset_id})
        AuditLog.write("tutor.video_intro.updated", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id), meta={"assetId": vi.asset_id})
        return Response({"ok": True, "status": vi.status})

    @transaction.atomic
    def delete(self, request):
        tp = self.ensure_profile(request.user)
        TutorVideoIntro.objects.filter(tutor=tp).update(status="empty", asset_id="", url="", duration_sec=None, error_code="")
        emit_profile_updated(tp.user_id, "video_intro_deleted")
        AuditLog.write("tutor.video_intro.deleted", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id))
        return Response(status=204)


class TutorTeachingTagsView(APIView, EnsureTutorProfileMixin):
    permission_classes = [IsTutor]

    @extend_schema(responses={200: TeachingTagsSerializer})
    def get(self, request):
        tp = self.ensure_profile(request.user)
        return Response({"levels": tp.level_tags, "examTags": tp.exam_tags})

    @transaction.atomic
    @extend_schema(request=TeachingTagsSerializer, responses={200: OpenApiTypes.OBJECT})
    def put(self, request):
        tp = self.ensure_profile(request.user)
        s = TeachingTagsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        # Update tutor teaching tags (levels/examTags)
        tp.level_tags = s.validated_data.get("levels", [])[:6]
        if "examTags" in s.validated_data:
            tp.exam_tags = s.validated_data.get("examTags", [])
        tp.save(update_fields=["level_tags", "exam_tags", "updated_at"])
        AuditLog.write("tutor.teaching_tags.updated", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id))
        emit_profile_updated(tp.user_id, "teaching_tags_updated", {"levels": tp.level_tags, "examTags": tp.exam_tags})
        return Response({"levels": tp.level_tags, "examTags": tp.exam_tags})


# ---------------- Public Listing / Detail -----------------

class TutorPublicSearchView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        qs = TutorSearchCursorSerializer(data=request.GET)
        if not qs.is_valid():
            return Response({
                "type": "https://api.limify.uz/errors/validation",
                "title": "Validation error",
                "status": 400,
                "detail": "Invalid query parameters",
                "code": "VALIDATION_ERROR",
                "fields": qs.errors,
            }, status=400)
        params = qs.validated_data
        items, cursor_meta, facets = search_tutors(params)
        out = TutorSearchOutSerializer({
            "items": items,
            "cursor": cursor_meta,
            "facets": facets,
        }).data
        return Response(out)


class TutorPublicDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, tutor_id: int):
        # Query params that affect output (must be part of cache key)
        subject_param = request.GET.get("subject")
        raw_courses_limit = request.GET.get("groupCoursesLimit") or request.GET.get("coursesLimit")

        # Simple cache per tutor for 60s
        cache_key = f"tutor_profile:{tutor_id}:subject={subject_param or ''}:coursesLimit={raw_courses_limit or 'all'}"
        cached = cache.get(cache_key)
        if cached:
            # Refresh volatile presence before return
            cached_out = dict(cached)
            cached_out["isOnline"] = is_online(tutor_id)
            return Response(cached_out)
        tp = TutorProfile.objects.filter(user_id=tutor_id, status__in=["approved", "under_review"]).first()
        if not tp:
            return Response({
                "type": "https://api.limify.uz/errors/not-found",
                "title": "Tutor not found",
                "status": 404,
                "detail": "Tutor not found or not approved",
                "code": "NOT_FOUND",
            }, status=404)
        from courses.models import GroupCourse

        # Base queryset for published courses (both individual and group)
        course_statuses = [
            GroupCourse.Status.PUBLISHED,
            GroupCourse.Status.IN_PROGRESS,
            GroupCourse.Status.FULL,
        ]
        base_courses_qs = (
            tp.group_courses.filter(status__in=course_statuses)
            .select_related("subject", "tutor")
            .prefetch_related("schedules")
            .order_by("monthly_price_uzs", "created_at")
        )

        # Optional subject filter for UI selection
        selected_course = None
        if subject_param:
            selected_course = base_courses_qs.filter(subject__slug=subject_param).first()
            if not selected_course:
                return problem(status=400, code="INVALID_SUBJECT", detail="Unknown subject")
        else:
            selected_course = base_courses_qs.first()
        # header
        full_name = f"{tp.first_name} {tp.last_name}".strip()
        # languages in structured shape (code+label+proficiency)
        def lang_label(code: str) -> str:
            mapping = {"uz": "O‘zbek", "ru": "Rus", "en": "Ingliz"}
            return mapping.get(code, code)
        prof_map = getattr(tp, "languages_prof", {}) or {}
        languages_block = [
            {"code": c, "label": lang_label(c), "proficiency": prof_map.get(c, "")}
            for c in (tp.languages or [])
        ]
        # Course cards (monthly pricing)
        subjects_cards = []
        for c in base_courses_qs:
            subjects_cards.append({
                "courseId": str(c.id),
                "courseType": c.course_type,
                "subjectSlug": c.subject.slug,
                "title": c.title,
                "monthlyPriceUzs": c.monthly_price_uzs,
                "durationMonths": c.duration_months,
                "lessonsPerWeek": c.lessons_per_week,
                "lessonDurationMinutes": c.lesson_duration_minutes,
                "maxStudents": c.max_students,
                "minStudents": c.min_students,
                "status": c.status,
            })
        # availability preview: derive nextSlot via availability service
        # We'll compute locally using generate_slots for next 7 days (UTC in spec)
        from .availability import generate_slots
        from datetime import date, timedelta
        try:
            slots = generate_slots(tp, date.today(), date.today() + timedelta(days=7), 30, return_local=False)
            # filter out booked/time-off like public availability
            if slots:
                from booking.models import Booking
                from .time_off import get_time_off_ranges
                from django.utils.dateparse import parse_datetime as _pd
                from zoneinfo import ZoneInfo as _ZI
                start_dt = _pd(slots[0]["start"]).astimezone(_ZI("UTC"))
                end_dt = _pd(slots[-1]["end"]).astimezone(_ZI("UTC"))
                booked = list(Booking.objects.filter(
                    tutor_id=tp.user_id, start_at__lt=end_dt, end_at__gt=start_dt,
                    status__in=[Booking.Status.CONFIRMED, Booking.Status.PENDING_PAYMENT]
                ).values_list("start_at", "end_at"))
                time_off = get_time_off_ranges(tp, date.today(), date.today() + timedelta(days=7))
                filtered = []
                for ss in slots:
                    st = _pd(ss["start"]).astimezone(_ZI("UTC"))
                    en = _pd(ss["end"]).astimezone(_ZI("UTC"))
                    if any(b_s < en and st < b_e for b_s, b_e in booked):
                        continue
                    if any(to_s < en and st < to_e for to_s, to_e in time_off):
                        continue
                    filtered.append(ss)
                slots = filtered
            next_slot = slots[0]["start"] if slots else None
        except Exception:
            next_slot = None
        # levels/exam tags
        levels = sorted({lv for c in base_courses_qs for lv in (c.levels or [])})
        # education & certifications (structured) — map from free-text or qual_docs
        education = list(getattr(tp, "education_items", []) or [])
        certs = []
        for doc in tp.qual_docs.all():
            certs.append({
                "title": doc.name,
                "issuer": getattr(doc, "issuer", "") or "",
                "year": getattr(doc, "year", None),
                "verification": "verified" if tp.kyc_status == "verified" else "pending",
            })
        # media
        video = getattr(tp, "video_intro", None)
        media = {
            "introVideo": (
                {
                    "url": video.url,
                    "durationSec": video.duration_sec,
                    "thumbUrl": getattr(video, "thumb_url", None) or None,
                }
                if video and video.status == "ready" else None
            )
        }
        # badges
        badges = []
        if tp.kyc_status == "verified":
            badges.append("verified")
        from django.utils import timezone
        if (timezone.now() - tp.created_at).days <= 14:
            badges.append("new")
        # stats
        # map experience bucket to approximate number
        exp_map = {"<1": 0, "1-2": 2, "3-5": 5, "6-10": 10, "10+": 10}
        stats = {
            "ratingAvg": float(tp.rating or 0),
            "reviewsCount": tp.reviews_count,
            "lessonsCount": tp.lessons_count,
            "studentsCount": tp.students_count,
            "yearsExperience": exp_map.get(tp.experience_years or "", 0),
        }

        # Courses lists - separate individual and group courses.
        # Default: return all (no hard-coded limit). Optional query param can limit for lighter payloads.
        courses_limit = None
        if raw_courses_limit not in (None, ""):
            try:
                courses_limit = int(raw_courses_limit)
            except Exception:
                courses_limit = None
        if courses_limit is not None:
            courses_limit = max(0, min(200, courses_limit))
        from courses.serializers import GroupCourseListSerializer
        
        # Individual courses (1:1)
        individual_courses_qs = base_courses_qs.filter(course_type=GroupCourse.CourseType.INDIVIDUAL)
        individual_courses_total = individual_courses_qs.count()
        individual_limit = (courses_limit if courses_limit is not None else individual_courses_total)
        individual_courses_items = GroupCourseListSerializer(
            individual_courses_qs[:individual_limit],
            many=True,
        ).data
        
        # Group courses
        group_courses_qs = base_courses_qs.filter(course_type=GroupCourse.CourseType.GROUP)
        group_courses_total = group_courses_qs.count()
        group_limit = (courses_limit if courses_limit is not None else group_courses_total)
        group_courses_items = GroupCourseListSerializer(
            group_courses_qs[:group_limit],
            many=True,
        ).data
        
        out = {
            "id": tp.user_id,
            "fullName": full_name,
            "avatarUrl": tp.avatar_url or None,
            "headline": tp.headline,
            "location": {"city": getattr(tp, "location_city", ""), "country": getattr(tp, "location_country", ""), "tz": tp.timezone},
            "isVerified": tp.kyc_status == "verified",
            # fill isOnline dynamically after caching
            "isOnline": False,
            "languages": languages_block,
            "stats": stats,
            "bio": tp.bio,
            "subjects": subjects_cards,
            "defaultSelectedSubject": (selected_course.subject.slug if selected_course else None),
            "availabilityPreview": {"nextSlotUtc": next_slot, "slotMinutes": 30},
            "teachingLevels": levels,
            "examPrep": tp.exam_tags or [],
            "education": education,
            "certifications": certs,
            "media": media,
            "badges": badges,
            "individualCourses": {
                "items": individual_courses_items,
                "total": individual_courses_total,
                "limit": individual_limit,
            },
            "groupCourses": {
                "items": group_courses_items,
                "total": group_courses_total,
                "limit": group_limit,
            },
        }
        # cache for 60s without volatile presence
        to_cache = dict(out)
        to_cache["isOnline"] = False
        cache.set(cache_key, to_cache, timeout=60)
        out["isOnline"] = is_online(tp.user_id)
        return Response(out)


class TutorReviewsSummaryView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, tutor_id: int):
        cache_key = f"reviews_summary:{tutor_id}"
        cached = cache.get(cache_key)
        if cached:
            return Response(cached)
        qs = Review.objects.filter(tutor_id=tutor_id).values("rating").annotate(c=Count("id"))
        total = sum(r["c"] for r in qs) if qs else 0
        agg = Review.objects.filter(tutor_id=tutor_id).aggregate(a=Avg("rating"))
        avg = agg.get("a") or 0
        counts = {str(i): 0 for i in range(1, 6)}
        for r in qs:
            counts[str(r["rating"])] = r["c"]
        out = {"avg": round(float(avg), 1), "total": total, "counts": counts}
        cache.set(cache_key, out, timeout=300)
        return Response(out)


class TutorReviewsListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, tutor_id: int):
        # Cursor pagination using base64("iso:id") and enriched payload
        try:
            limit = max(1, min(50, int(request.GET.get("limit", "10"))))
        except Exception:
            limit = 10
        rating_filter = request.GET.get("rating")
        cursor = request.GET.get("cursor")

        def _decode_cursor(token: str):
            try:
                raw = b64decode(token + "==").decode("utf-8")
                if ":" in raw:
                    iso, _id = raw.rsplit(":", 1)
                    return _parse_dt(iso), int(_id)
                data = json.loads(raw)
                return _parse_dt(data.get("createdAt")), int(data.get("id"))
            except Exception:
                return None, None

        def _encode_cursor(iso: str, _id: int) -> str:
            raw = f"{iso}:{_id}"
            return b64encode(raw.encode("utf-8")).decode("utf-8").rstrip("=")

        qs = Review.objects.filter(tutor_id=tutor_id)
        if rating_filter:
            try:
                qs = qs.filter(rating=int(rating_filter))
            except Exception:
                pass
        after_dt, after_id = (None, None)
        if cursor:
            after_dt, after_id = _decode_cursor(cursor)
            if after_dt and after_id:
                qs = qs.filter(Q(created_at__lt=after_dt) | Q(created_at=after_dt, id__lt=after_id))
        # N+1 optimization: annotate totals using Subquery
        from django.db.models import Count as _Count, OuterRef, Subquery, IntegerField
        from courses.models import CourseSession, SessionParticipant
        lessons_cnt = (
            SessionParticipant.objects.filter(
                subscription__student_id=OuterRef("student_id"),
                status=SessionParticipant.Status.ATTENDED,
                session__status=CourseSession.Status.COMPLETED,
                session__course__tutor__user_id=tutor_id,
            )
            .values("subscription__student_id")
            .annotate(c=_Count("id"))
            .values("c")[:1]
        )
        # Helpful votes count (new ReviewHelpful model)
        from reviews.models import ReviewHelpful
        help_cnt = ReviewHelpful.objects.filter(review_id=OuterRef("pk")).values("review_id").annotate(c=_Count("id")).values("c")[:1]
        qs = qs.annotate(
            total_lessons=Subquery(lessons_cnt, output_field=IntegerField()),
            helpful_count=Subquery(help_cnt, output_field=IntegerField()),
        )
        qs = qs.select_related(
            "booking",
            "session_participant",
            "session_participant__session",
            "session_participant__session__course",
            "session_participant__session__course__subject",
            "student",
            "student__student_profile",
            "reply",
        ).order_by("-created_at", "-id")[: limit + 1]
        items = []
        for r in qs[:limit]:
            # Compute aggregates
            lessons = getattr(r, "total_lessons", 0) or 0
            helpful = getattr(r, "helpful_count", 0) or 0
            # subject from course session (preferred), fallback to legacy booking
            subject = None
            sp0 = getattr(r, "session_participant", None)
            sess0 = getattr(sp0, "session", None) if sp0 else None
            course0 = getattr(sess0, "course", None) if sess0 else None
            subj0 = getattr(course0, "subject", None) if course0 else None
            if subj0 is not None:
                subject = getattr(subj0, "slug", None) or getattr(subj0, "name", None)
            if subject is None and getattr(r, "booking", None) is not None:
                subject = getattr(r.booking, "subject_slug", None) or getattr(r.booking, "subject_name", None)
            # tutor reply (prefer ReviewReply model; fallback to legacy fields)
            reply = None
            rr = getattr(r, "reply", None)
            if rr is not None and getattr(rr, "reply", ""):
                ts = getattr(rr, "created_at", None)
                reply = {"text": rr.reply, "createdAt": (ts.isoformat().replace("+00:00", "Z") if ts else None)}
            elif hasattr(r, "reply_text") and r.reply_text:
                ts = getattr(r, "reply_at", None)
                reply = {"text": r.reply_text, "createdAt": (ts.isoformat().replace("+00:00", "Z") if ts else None)}
            # Student display meta from User + StudentProfile avatar if available
            sp = getattr(r.student, "student_profile", None)
            if sp and (getattr(sp, 'first_name', '') or getattr(sp, 'last_name', '')):
                student_name = f"{getattr(sp, 'first_name', '')} {getattr(sp, 'last_name', '')}".strip()
            else:
                student_name = (f"{getattr(r.student, 'first_name', '')} {getattr(r.student, 'last_name', '')}".strip() or r.student.phone)
            student_avatar = getattr(sp, "avatar_url", None) if sp else None
            # subject chip title mapping
            subject_title_map = {"english": "General English", "ielts": "IELTS Prep"}
            subject_title = subject_title_map.get(subject, subject)
            items.append({
                "id": r.id,
                "student": {"id": r.student_id, "name": student_name, "avatar": student_avatar},
                "subject": subject,
                "subjectTitle": subject_title,
                "totalLessonsWithTutor": lessons,
                "createdAt": r.created_at.isoformat().replace("+00:00", "Z"),
                "rating": r.rating,
                "comment": r.comment,
                "helpfulCount": helpful,
                "tutorReply": reply,
            })

        next_cursor = None
        if len(qs) > limit:
            last = qs[limit - 1]
            next_cursor = _encode_cursor(last.created_at.isoformat().replace("+00:00", "Z"), last.id)
        return paginated_response(items=items, next_cursor=next_cursor)


class TutorResourcesView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, tutor_id: int):
        tp = TutorProfile.objects.filter(user_id=tutor_id).first()
        if not tp:
            return Response({
                "type": "https://api.limify.uz/errors/not-found",
                "title": "Tutor not found",
                "status": 404,
                "detail": "Tutor not found",
                "code": "NOT_FOUND",
            }, status=404)
        items = []
        for r in TutorResource.objects.filter(tutor=tp, is_public=True).order_by("-updated_at")[:100]:
            it = {"id": r.id, "title": r.title, "type": r.type, "size": r.size}
            if r.type == "video":
                it["streamUrl"] = r.file_url
            elif r.type == "link":
                it["url"] = r.file_url
            else:
                it["downloadUrl"] = r.file_url
            items.append(it)
        return list_response(items=items)
