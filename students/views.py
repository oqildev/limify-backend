# students/views.py
from rest_framework.views import APIView
import logging
from rest_framework.response import Response
from rest_framework import status, permissions
from django.contrib.auth import get_user_model
from .models import StudentProfile
from drf_spectacular.utils import extend_schema
from drf_spectacular.types import OpenApiTypes
from .serializers import (
    StudentLearningProfileSerializer,
    StudentMeSerializer,
    StudentAvatarUpdateSerializer,
    ActivityFeedOutSerializer,
    ActivityFeedQuerySerializer,
    StudentSessionsQuerySerializer,
    StudentSessionsOutSerializer,
)
from .utils import get_student_timezone
from authapp.models import AuditLog
from django.utils import timezone
from users.models import normalize_e164
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from zoneinfo import ZoneInfo
from datetime import datetime
from core.storage import public_cdn_url_for_key
from django.conf import settings

User = get_user_model()


def _to_iso_z(dt) -> str:
    """Return ISO-8601 in UTC with 'Z' suffix."""
    if not dt:
        return None
    utc = ZoneInfo("UTC")
    return dt.astimezone(utc).isoformat().replace("+00:00", "Z")


def _weekday_name(weekday: int) -> str:
    # 0=Monday
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    try:
        return days[int(weekday)]
    except Exception:
        return ""

class EnsureStudentProfileMixin:
    def ensure_profile(self, user):
        sp, _ = StudentProfile.objects.get_or_create(user=user)
        return sp

class StudentLearningProfileView(APIView, EnsureStudentProfileMixin):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=StudentLearningProfileSerializer, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request):
        sp = self.ensure_profile(request.user)
    # Guard: student account step already completed by OTP verify, nothing else to guard
        s = StudentLearningProfileSerializer(sp, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        # Activate immediately (legacy separate 'complete' step removed)
        if sp.status != "active":
            sp.status = "active"
            sp.save(update_fields=["status"])
        user = request.user
        full_name = f"{user.first_name} {user.last_name}".strip() or user.phone
        return Response({
            "ok": True,
            "user": {
                "id": user.id,
                "firstName": user.first_name or "",
                "lastName": user.last_name or "",
                "fullName": full_name,
                "primaryRole": "student",
                "createdAt": user.date_joined.isoformat(),
            },
            "role": "student",
            "next": "student-dashboard",
        })

class StudentMeView(APIView, EnsureStudentProfileMixin):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        sp = self.ensure_profile(request.user)
        data = StudentMeSerializer(sp).data
        # Return minimal user meta consistent with other endpoints
        return Response({
            "user": {
                "id": request.user.id,
                "firstName": request.user.first_name or "",
                "lastName": request.user.last_name or "",
                "phone": getattr(request.user, "phone", None),
                "email": getattr(request.user, "email", None),
                "primaryRole": "student",
                "createdAt": request.user.date_joined.isoformat(),
            },
            "profile": data,
        })

    @extend_schema(request=StudentMeSerializer, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request):
        sp = self.ensure_profile(request.user)
        s = StudentMeSerializer(sp, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        # Update account fields (email/phone) if present
        u = request.user
        user_name_update_fields = []
        if "first_name" in s.validated_data:
            if (u.first_name or "") != (sp.first_name or ""):
                u.first_name = sp.first_name or ""
                user_name_update_fields.append("first_name")
        if "last_name" in s.validated_data:
            if (u.last_name or "") != (sp.last_name or ""):
                u.last_name = sp.last_name or ""
                user_name_update_fields.append("last_name")
        if user_name_update_fields:
            u.save(update_fields=user_name_update_fields)

        # Email update (optional, allow clearing to null)
        if "email" in request.data:
            raw_email = request.data.get("email")
            email_val = (raw_email or "").strip()
            if email_val == "":
                email_val = None
            else:
                try:
                    validate_email(email_val)
                except ValidationError:
                    return Response({
                        "type": "https://api.limify.uz/errors/email-invalid",
                        "title": "Invalid email",
                        "status": 422,
                        "detail": "Email format is invalid",
                        "code": "EMAIL_INVALID",
                        "fields": {"email": ["Invalid format"]},
                    }, status=422)
                # Uniqueness (case-insensitive) check excluding self
                from django.contrib.auth import get_user_model
                UserModel = get_user_model()
                if email_val and UserModel.objects.filter(email__iexact=email_val).exclude(id=u.id).exists():
                    return Response({
                        "type": "https://api.limify.uz/errors/email-taken",
                        "title": "Email already in use",
                        "status": 409,
                        "detail": "Email already in use",
                        "code": "EMAIL_TAKEN",
                        "fields": {"email": ["Already in use"]},
                    }, status=409)
            # apply
            u.email = email_val
            u.save(update_fields=["email"])  # save triggers normalization too

        # Phone update (E.164 normalized)
        if "phone" in request.data:
            raw_phone = request.data.get("phone") or ""
            try:
                normalized = normalize_e164(raw_phone)
            except Exception:
                return Response({
                    "type": "https://api.limify.uz/errors/phone-invalid",
                    "title": "Invalid phone",
                    "status": 422,
                    "detail": "Phone must be in E.164 format",
                    "code": "PHONE_INVALID",
                    "fields": {"phone": ["Invalid format"]},
                }, status=422)
            # Uniqueness
            from django.contrib.auth import get_user_model
            UserModel = get_user_model()
            if UserModel.objects.filter(phone=normalized).exclude(id=u.id).exists():
                return Response({
                    "type": "https://api.limify.uz/errors/phone-taken",
                    "title": "Phone already in use",
                    "status": 409,
                    "detail": "Phone already in use",
                    "code": "PHONE_TAKEN",
                    "fields": {"phone": ["Already in use"]},
                }, status=409)
            u.phone = normalized
            u.save(update_fields=["phone"])  # username field update
        # Keep student profile active once user edits any field
        if sp.status != "active":
            sp.status = "active"
            sp.save(update_fields=["status"])
        return Response({
            "ok": True,
            "profile": StudentMeSerializer(sp).data,
        })


class StudentAvatarUpdateView(APIView, EnsureStudentProfileMixin):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=StudentAvatarUpdateSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        sp = self.ensure_profile(request.user)
        s = StudentAvatarUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)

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

        if not url:
            return Response({
                "type": "https://api.limify.uz/errors/validation",
                "title": "Validation error",
                "status": 400,
                "detail": "key or url is required",
                "code": "VALIDATION_ERROR",
            }, status=400)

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

        sp.avatar_url = url
        sp.save(update_fields=["avatar_url"])
        try:
            AuditLog.write(
                "student.avatar.updated",
                user=request.user,
                entity="student_profile",
                entity_id=str(sp.user_id),
                meta={"key": key or None},
            )
        except Exception:
            pass

        return Response({"ok": True, "avatarUrl": sp.avatar_url})

## Removed StudentCompleteView: completion is now implicit in learning profile update


class StudentSessionsView(APIView):
    """Student schedule: course sessions (group + individual courses), grouped by local day."""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        responses=StudentSessionsOutSerializer,
        summary="Student sessions (grouped by day)",
        description="Returns a schedule for the authenticated student (course sessions), grouped by local date (X-Timezone).",
    )
    def get(self, request):
        uid = request.user.id

        # Accept both `from` (preferred) and legacy `from_` query params.
        query_data = request.GET.copy()
        if "from" in query_data and "from_" not in query_data:
            query_data["from_"] = query_data.get("from")

        qs = StudentSessionsQuerySerializer(data=query_data)
        qs.is_valid(raise_exception=True)
        limit = qs.validated_data.get("limit", 50)
        offset = qs.validated_data.get("offset", 0)
        from_date = qs.validated_data.get("from")
        to_date = qs.validated_data.get("to")
        status_q = qs.validated_data.get("status")
        upcoming_q = qs.validated_data.get("upcoming")
        history_q = qs.validated_data.get("history")

        # Backward/FE convenience flags
        # status has precedence; otherwise upcoming/history booleans map to status
        if not status_q:
            if upcoming_q is True:
                status_q = "upcoming"
            elif history_q is True:
                status_q = "history"

        # Timezone priority: header -> student profile -> fallback
        tz_name = (request.headers.get("X-Timezone") or "").strip()
        if not tz_name:
            sp = StudentProfile.objects.filter(user_id=uid).first()
            tz_name = get_student_timezone(sp) if sp else "Asia/Tashkent"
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
            return Response(
                {
                    "type": "https://api.limify.uz/errors/validation",
                    "title": "Validation error",
                    "status": 400,
                    "detail": "'to' must be >= 'from'",
                    "code": "VALIDATION_ERROR",
                    "fields": {"to": ["must_be_gte_from"]},
                },
                status=400,
            )

        # Hard cap range for safety
        max_days = 62
        if (to_date - from_date).days > max_days:
            return Response(
                {
                    "type": "https://api.limify.uz/errors/validation",
                    "title": "Validation error",
                    "status": 400,
                    "detail": f"Range too large (max {max_days} days)",
                    "code": "VALIDATION_ERROR",
                    "fields": {"to": ["range_too_large"]},
                },
                status=400,
            )

        # Build UTC boundaries using local midnight. End is exclusive.
        start_local = datetime.combine(from_date, datetime.min.time()).replace(tzinfo=tzinfo)
        end_local = datetime.combine(to_date + timezone.timedelta(days=1), datetime.min.time()).replace(tzinfo=tzinfo)
        utc = ZoneInfo("UTC")
        start_utc = start_local.astimezone(utc)
        end_utc = end_local.astimezone(utc)

        now_utc = timezone.now().astimezone(utc)

        # Course sessions (active-ish subscriptions)
        sessions = []
        try:
            from courses.models import CourseSubscription, CourseSession

            active_course_ids = list(
                CourseSubscription.objects.filter(
                    student_id=uid,
                    status__in=[
                        CourseSubscription.Status.ACTIVE,
                        CourseSubscription.Status.TRIAL,
                        CourseSubscription.Status.PENDING,
                        CourseSubscription.Status.PAUSED,
                    ],
                ).values_list("course_id", flat=True)
            )
            if active_course_ids:
                qs_sessions = CourseSession.objects.filter(
                    course_id__in=active_course_ids,
                    start_at__gte=start_utc,
                    start_at__lt=end_utc,
                )

                # Optional status filters
                # - upcoming: active+future lessons only (scheduled/live and not ended)
                # - history: completed lessons only
                if status_q and status_q != "all":
                    if status_q == "upcoming":
                        qs_sessions = qs_sessions.filter(
                            status__in=[CourseSession.Status.SCHEDULED, CourseSession.Status.LIVE],
                            end_at__gte=now_utc,
                        )
                    elif status_q == "history":
                        qs_sessions = qs_sessions.filter(
                            status__in=[CourseSession.Status.COMPLETED, CourseSession.Status.CANCELED],
                            end_at__lt=now_utc,
                        )
                    elif status_q in (
                        CourseSession.Status.SCHEDULED,
                        CourseSession.Status.LIVE,
                        CourseSession.Status.COMPLETED,
                        CourseSession.Status.CANCELED,
                    ):
                        qs_sessions = qs_sessions.filter(status=status_q)

                sessions = list(
                    qs_sessions.select_related("course", "course__tutor", "course__subject").order_by("start_at")
                )
        except Exception:
            sessions = []

        # Normalize items
        items = []
        for s in sessions:
            start_at = s.start_at
            end_at = s.end_at
            start_local_dt = start_at.astimezone(tzinfo)
            end_local_dt = end_at.astimezone(tzinfo)
            can_join = (
                s.status in ["scheduled", "live"]
                and (start_at - timezone.timedelta(minutes=10)) <= now_utc <= (end_at + timezone.timedelta(minutes=15))
            )

            course = getattr(s, "course", None)
            tutor = getattr(course, "tutor", None) if course else None
            tutor_full = ""
            if tutor:
                tutor_full = f"{tutor.first_name} {tutor.last_name}".strip()
            subj = getattr(course, "subject", None) if course else None
            subj_payload = None
            if subj:
                subj_payload = {"slug": getattr(subj, "slug", "") or "", "name": getattr(subj, "name", "") or ""}

            course_title = getattr(course, "title", "") if course else ""
            title = (getattr(s, "title", "") or "").strip() or (f"{course_title} • Session #{s.session_number}" if course_title else f"Session #{s.session_number}")

            course_type = (getattr(course, "course_type", None) or "group") if course else "group"
            item_type = "individual" if course_type == "individual" else "group"

            items.append(
                {
                    "type": item_type,
                    "id": str(s.id),
                    "sessionId": str(s.id),
                    "startAtUTC": _to_iso_z(start_at),
                    "endAtUTC": _to_iso_z(end_at),
                    "startAtLocal": start_local_dt.isoformat(),
                    "endAtLocal": end_local_dt.isoformat(),
                    "status": s.status,
                    "title": title,
                    "tutor": {"id": int(getattr(tutor, "user_id", 0)), "fullName": tutor_full} if tutor else None,
                    "subject": subj_payload,
                    "course": {
                        "id": str(getattr(course, "id", "")),
                        "title": course_title,
                        "subject": subj_payload,
                    }
                    if course
                    else None,
                    "sessionNumber": int(s.session_number),
                    "join": {
                        "allowed": bool(can_join),
                        "endpoint": f"/v1/lessons/{s.id}/join",
                    },
                }
            )

        # Sort by UTC start
        def _start_key(it: dict):
            try:
                return it.get("startAtUTC") or ""
            except Exception:
                return ""

        items.sort(key=_start_key)

        total_sessions = len(items)
        page = items[offset : offset + limit]
        has_more = total_sessions > (offset + limit)

        # Group by local day based on startAtLocal
        day_map = {}
        for it in page:
            # startAtLocal is ISO string with offset; parse via fromisoformat
            try:
                dt_local = datetime.fromisoformat(it["startAtLocal"])
                d = dt_local.date()
                weekday = int(d.weekday())
                key = d.isoformat()
            except Exception:
                d = from_date
                weekday = int(d.weekday())
                key = d.isoformat()

            if key not in day_map:
                day_map[key] = {
                    "date": d.isoformat(),
                    "weekday": weekday,
                    "weekdayName": _weekday_name(weekday),
                    "sessions": [],
                }
            day_map[key]["sessions"].append(it)

        day_groups = list(day_map.values())
        day_groups.sort(key=lambda g: g.get("date") or "")

        # Total days across all sessions (not just page)
        all_days = set()
        for it in items:
            try:
                dt_local = datetime.fromisoformat(it["startAtLocal"])
                all_days.add(dt_local.date().isoformat())
            except Exception:
                continue

        return Response(
            {
                "items": day_groups,
                "totalSessions": total_sessions,
                "totalDays": len(all_days),
                "limit": limit,
                "offset": offset,
                "hasMore": has_more,
                "timezone": tz_name,
                "range": {"from": from_date.isoformat(), "to": to_date.isoformat()},
            }
        )


class StudentActivitiesListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses=ActivityFeedOutSerializer, summary="Student activity feed (humanized)")
    def get(self, request):
        log = logging.getLogger(__name__)
        log.debug("[ACTIVITIES] incoming query params=%s user=%s", dict(request.GET), getattr(request.user, 'id', None))
        uid = request.user.id
        # Defensive: sanitize malformed limit like '20TOKEN...' by extracting leading digits
        data = request.GET.copy()
        # Drop legacy/removed params (backward compatibility so old FE calls don't 400)
        for legacy_key in ["cursor", "since", "nextCursor"]:
            if legacy_key in data:
                data.pop(legacy_key)
        raw_limit = data.get("limit")
        if raw_limit and not raw_limit.isdigit():
            import re
            m = re.match(r"(\d+)", raw_limit)
            if m:
                data["limit"] = m.group(1)
        qs = ActivityFeedQuerySerializer(data=data)
        from rest_framework.exceptions import ValidationError as DRFValidationError
        try:
            qs.is_valid(raise_exception=True)
        except DRFValidationError as e:
            log.warning("[ACTIVITIES] query validation failed errors=%s raw=%s", getattr(e, 'detail', None), dict(request.GET))
            raise
        limit = qs.validated_data.get("limit")
        log.debug("[ACTIVITIES] validated params limit=%s", limit)

        # Collect source objects first (larger pool than limit for merging)
        # NOTE: Old booking Payment model removed - activities now from AuditLog only
        logs_q = AuditLog.objects.filter(user_id=uid)
        logs = list(logs_q.order_by("-created_at")[: limit * 2])

        # Transform to unified events
        events = []
        # Booking related audit actions mapping -> taxonomy
        def map_audit(a: AuditLog):
            action = a.action or ""
            typ = None
            icon = "activity_generic"
            if action.startswith("booking."):
                if action.endswith("create"):
                    typ = "booking_created"; icon = "booking_created"
                elif action.endswith("confirm"):
                    typ = "booking_confirmed"; icon = "booking_confirmed"
                elif action.endswith("cancel"):
                    typ = "booking_canceled"; icon = "booking_canceled"
                elif action.endswith("reschedule"):
                    typ = "booking_rescheduled"; icon = "booking_rescheduled"
            elif action.startswith("lesson."):
                if action.endswith("start"):
                    typ = "lesson_started"; icon = "lesson_started"
                elif action.endswith("complete"):
                    typ = "lesson_completed"; icon = "lesson_completed"
            elif action.startswith("payment."):
                if action.endswith("paid"):
                    typ = "payment_paid"; icon = typ
                elif action.endswith("failed"):
                    typ = "payment_failed"; icon = typ
            if not typ:
                # fallback generic log
                typ = "log_event"
            # Humanized title/subtitle heuristics
            title = action.replace("_", " ").replace(".", " ")
            subtitle = ""
            return {
                "id": f"act_log_{a.id}",
                "type": typ,
                "title": title,
                "subtitle": subtitle,
                "icon": icon,
                "related_ids": {"booking_id": a.entity_id or None, "tutor_id": None, "student_id": str(uid)},
                "created_at": a.created_at,
            }

        for a in logs:
            events.append(map_audit(a))

        # Merge + sort desc then slice
        events.sort(key=lambda e: (e["created_at"], e["id"]), reverse=True)
        page = events[:limit]

        # Serialize
        def fmt_ts(dt):
            # ensure UTC ISO without microseconds + 'Z'
            from datetime import timezone as _dt_tz
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_dt_tz.utc)
            dt = dt.astimezone(_dt_tz.utc).replace(microsecond=0)
            return dt.isoformat().replace('+00:00','Z')

        out_items = [{
            "id": ev["id"],
            "type": ev["type"],
            "title": ev["title"],
            "subtitle": ev["subtitle"],
            "icon": ev["icon"],
            "related_ids": ev["related_ids"],
            "created_at": fmt_ts(ev["created_at"]),
        } for ev in page]
        body = {"items": out_items, "limit": limit}
        return Response(body)

