from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from rest_framework import status
from rest_framework.exceptions import ValidationError
from core.response import list_response
from core.problem import problem
from django.shortcuts import get_object_or_404
from django.db import transaction
from drf_spectacular.utils import extend_schema, OpenApiExample, OpenApiResponse
from .models import Booking, BookingMaterial
from django.utils import timezone
from django.db.models import Q, Sum, Count
from django.db import transaction
from django.core.cache import cache
from authapp.models import AuditLog
from drf_spectacular.types import OpenApiTypes
from django.http import HttpResponse
from tutors.models import TutorProfile
from zoneinfo import ZoneInfo
import base64
import json
from datetime import datetime
import uuid

from courses.serializers import SubscribeSerializer, CourseSubscriptionSerializer
from courses.models import GroupCourse
from courses.services import SubscriptionService

from django.conf import settings
from core.storage import generate_presigned_s3_put, generate_presigned_s3_url
from core.utils_files import sanitize_filename, build_key


def booking_deprecated_response(request):
    return problem(410, "BOOKING_DEPRECATED", request=request)


class TutorBookingAcceptView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=None,
        responses={200: OpenApiResponse(description="Payment intent created")},
        examples=[OpenApiExample("Accept example", value={"paymentIntent": {"id": "uuid", "provider": "mock", "clientSecret": "uuid"}})],
        summary="Tutor accepts a booking request"
    )
    @transaction.atomic
    def post(self, request, id: str):
        return booking_deprecated_response(request)
        b = get_object_or_404(Booking, id=id, tutor_id=request.user.id)
        if b.status != Booking.Status.REQUESTED:
            return problem(400, "INVALID_STATE", request=request)
        from payments.services import create_payment_intent
        # Guard: start_at in future
        import django.utils.timezone as tz
        if b.start_at <= tz.now():
            raise ValidationError({"code": "START_IN_PAST", "start_at": ["Datetime cannot be in the past"]})
        b.status = Booking.Status.PENDING_PAYMENT
        b.save(update_fields=["status", "updated_at"])
        intent = create_payment_intent(b, request)
        return Response({"paymentIntent": intent}, status=200)


class TutorBookingRejectView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=None,
        responses={200: OpenApiResponse(description="Booking request rejected")},
        examples=[OpenApiExample("Reject example", value={"ok": True})],
        summary="Tutor rejects a booking request"
    )
    @transaction.atomic
    def post(self, request, id: str):
        return booking_deprecated_response(request)
        b = get_object_or_404(Booking, id=id, tutor_id=request.user.id)
        if b.status != Booking.Status.REQUESTED:
            return problem(400, "INVALID_STATE", request=request)
        b.status = Booking.Status.CANCELED
        b.cancel_reason = Booking.CancelReason.TUTOR_REJECTED
        b.save(update_fields=["status", "cancel_reason", "updated_at"])
        return Response({"ok": True}, status=200)


class TutorBookingsListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(parameters=[], responses={200: OpenApiResponse(description="Tutor bookings list (cursor, counts)")}, summary="List tutor bookings (cursor, counts)")
    def get(self, request):
        return booking_deprecated_response(request)
        status_q = request.GET.get("status")
        qterm = request.GET.get("q")
        date_from = request.GET.get("from")
        date_to = request.GET.get("to")
        cursor = request.GET.get("cursor")
        try:
            limit = int(request.GET.get("limit") or 20)
        except Exception:
            limit = 20
        limit = max(1, min(50, limit))

        base_qs = Booking.objects.filter(tutor_id=request.user.id)
        # Filters
        if status_q:
            if status_q == "pending":
                base_qs = base_qs.filter(status__in=[Booking.Status.REQUESTED, Booking.Status.PENDING_PAYMENT])
            elif status_q == "today":
                # filter to today's confirmed/in_progress in tutor's TZ
                try:
                    tp = TutorProfile.objects.get(user_id=request.user.id)
                    tzinfo = ZoneInfo(tp.timezone or "UTC")
                except Exception:
                    tzinfo = ZoneInfo("UTC")
                now_local = timezone.now().astimezone(tzinfo)
                start = now_local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(ZoneInfo("UTC"))
                end = (start + timezone.timedelta(days=1))
                base_qs = base_qs.filter(status__in=[Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS], start_at__gte=start, start_at__lt=end)
            elif status_q == "upcoming":
                base_qs = base_qs.filter(status__in=[Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS], start_at__gte=timezone.now())
            elif status_q == "history":
                base_qs = base_qs.filter(status__in=[Booking.Status.COMPLETED, Booking.Status.CANCELED, Booking.Status.REFUNDED])
            else:
                base_qs = base_qs.filter(status=status_q)
        if date_from:
            try:
                base_qs = base_qs.filter(start_at__gte=timezone.datetime.fromisoformat(date_from))
            except Exception:
                pass
        if date_to:
            try:
                base_qs = base_qs.filter(start_at__lte=timezone.datetime.fromisoformat(date_to))
            except Exception:
                pass
        if qterm:
            # search student name or subject
            base_qs = base_qs.filter(
                Q(subject_name__icontains=qterm) |
                Q(student__first_name__icontains=qterm) |
                Q(student__last_name__icontains=qterm)
            )

        # Sorting defaults based on category
        if status_q in ("pending", Booking.Status.REQUESTED, Booking.Status.PENDING_PAYMENT):
            order_fields = ("-created_at", "-id")
        elif status_q in ("history", Booking.Status.CANCELED, Booking.Status.COMPLETED, Booking.Status.REFUNDED):
            order_fields = ("-end_at", "-id")
        else:
            order_fields = ("start_at", "id")  # today/upcoming/else

        qs = base_qs.order_by(*order_fields)

        # Cursor decode
        if cursor:
            try:
                raw = base64.urlsafe_b64decode(cursor.encode()).decode()
                cur = json.loads(raw)
                pivot1 = cur.get("k1")
                pivot2 = cur.get("k2")
                field = order_fields[0].lstrip("-")
                # Parse datetime pivots if needed
                if field in ("start_at", "end_at", "created_at", "updated_at") and isinstance(pivot1, str):
                    try:
                        dt = timezone.datetime.fromisoformat(pivot1)
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=ZoneInfo("UTC"))
                        pivot1 = dt
                    except Exception:
                        pass
                if order_fields[0].startswith("-"):
                    filt = Q(**{f"{field}__lt": pivot1}) | (Q(**{field: pivot1}) & Q(id__lt=pivot2))
                else:
                    filt = Q(**{f"{field}__gt": pivot1}) | (Q(**{field: pivot1}) & Q(id__gt=pivot2))
                qs = qs.filter(filt)
            except Exception:
                pass

        rows = list(qs.select_related("student").all()[: limit + 1])
        got_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = None
        if rows and got_more:
            last = rows[-1]
            k1 = getattr(last, order_fields[0].lstrip("-"))
            if isinstance(k1, datetime):
                k1 = k1.isoformat()
            k2 = str(last.id)
            next_cursor = base64.urlsafe_b64encode(json.dumps({"k1": k1, "k2": k2}).encode()).decode()

        def payment_status_for(b: Booking) -> str:
            # Old Payment model removed - booking system deprecated
            return "deprecated"

        items = []
        for b in rows:
            stu = b.student
            sp = getattr(stu, "student_profile", None)
            avatar = getattr(sp, "avatar_url", None) or getattr(stu, "avatar_url", None)
            items.append({
                "id": str(b.id),
                "student": {"id": stu.id, "fullName": f"{stu.first_name} {stu.last_name}".strip(), "avatarUrl": avatar},
                "subject": b.subject_name,
                "subjectSlug": b.subject_slug,
                "durationMin": b.duration_min,
                "startAtUTC": b.start_at.isoformat(),
                "endAtUTC": b.end_at.isoformat(),
                "priceMinor": b.price_minor_uzs,
                "currency": b.currency,
                "status": b.status,
                "requestedAt": b.created_at.isoformat(),
                "paymentStatus": payment_status_for(b),
                "note": "",
                "requirements": [],
            })

        # Counts
        base_all = Booking.objects.filter(tutor_id=request.user.id)
        now = timezone.now()
        pending_count = base_all.filter(status__in=[Booking.Status.REQUESTED, Booking.Status.PENDING_PAYMENT]).count()
        # today window in tutor TZ
        try:
            tp = TutorProfile.objects.get(user_id=request.user.id)
            tzinfo = ZoneInfo(tp.timezone or "UTC")
        except Exception:
            tzinfo = ZoneInfo("UTC")
        now_local = now.astimezone(tzinfo)
        start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(ZoneInfo("UTC"))
        end_local = start_local + timezone.timedelta(days=1)
        today_count = base_all.filter(status__in=[Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS], start_at__gte=start_local, start_at__lt=end_local).count()
        upcoming_count = base_all.filter(status__in=[Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS], start_at__gte=now).count()
        history_count = base_all.filter(status__in=[Booking.Status.COMPLETED, Booking.Status.CANCELED, Booking.Status.REFUNDED]).count()

        return Response({
            "items": items,
            **({"nextCursor": next_cursor} if next_cursor else {}),
            "counts": {"pending": pending_count, "today": today_count, "upcoming": upcoming_count, "history": history_count},
        })


class BookingCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    @extend_schema(
        request=SubscribeSerializer,
        responses={201: CourseSubscriptionSerializer},
        summary="Subscribe to a course (legacy alias: /bookings)"
    )
    def post(self, request):
        if "courseId" not in request.data:
            legacy_fields = {
                k: ["Deprecated. Use course subscriptions (monthly)"]
                for k in ["offerId", "subjectSlug", "subjectId", "tutorId", "startAtUTC", "durationMin"]
                if k in request.data
            }
            fields = legacy_fields or {"courseId": ["This field is required."]}
            return problem(410, "BOOKING_DEPRECATED", request=request, fields=fields)

        serializer = SubscribeSerializer(
            data=request.data,
            context={"request": request},
        )
        if not serializer.is_valid():
            raise ValidationError({"code": "VALIDATION_ERROR", **serializer.errors})

        course = GroupCourse.objects.get(id=serializer.validated_data["courseId"])
        subscription = SubscriptionService.create_subscription(
            course=course,
            student=request.user,
        )

        AuditLog.write(
            "subscription.create",
            user=request.user,
            entity="course_subscription",
            entity_id=str(subscription.id),
            meta={"courseId": str(course.id), "tutorId": str(course.tutor.user_id)},
        )

        return Response(CourseSubscriptionSerializer(subscription).data, status=201)


class BookingDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiResponse(description="Booking detail for confirmation page"), summary="Get booking detail")
    def get(self, request, id: str):
        return booking_deprecated_response(request)
        b = get_object_or_404(Booking, id=id)
        if request.user.id not in (b.student_id, b.tutor_id):
            return problem(403, "NOT_PARTICIPANT", detail="Must be booking participant", request=request)
        # Fee breakdown
        try:
            from payments.models import FeeConfig
            fee_percent = FeeConfig.get_active_percent()
        except Exception:
            try:
                from django.conf import settings as _settings
                fee_percent = getattr(_settings, "PLATFORM_FEE_PERCENT", 5)
            except Exception:
                fee_percent = 5
        platform_fee_minor = int(round(b.price_minor_uzs * (fee_percent / 100.0)))
        total_minor = b.price_minor_uzs + platform_fee_minor
        # invoice id from any paid payment
        pay = b.payments.filter(status__in=[Payment.Status.PAID, Payment.Status.CAPTURED, Payment.Status.SETTLED]).order_by("created_at").first()
        invoice_id = f"inv_{pay.id}" if pay else None
        ics_url = f"https://api.limify.uz/v1/bookings/{id}/ics"
        tutor = b.tutor
        full_name = f"{tutor.first_name} {tutor.last_name}".strip()
        verified = getattr(getattr(tutor, "tutor_profile", None), "status", "approved") == "approved"
        return Response({
            "id": str(b.id),
            "status": b.status,
            "tutor": {"id": str(tutor.id), "fullName": full_name, "verified": verified},
            "date": {"startAtUTC": b.start_at.isoformat(), "endAtUTC": b.end_at.isoformat()},
            "durationMin": b.duration_min,
            "breakdown": {"lessonPriceMinor": b.price_minor_uzs, "platformFeeMinor": platform_fee_minor, "totalMinor": total_minor},
            **({"invoiceId": invoice_id} if invoice_id else {}),
            "icsUrl": ics_url,
        })


class BookingICSView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiResponse(description="ICS file for booking"), summary="Booking ICS export")
    def get(self, request, id: str):
        return booking_deprecated_response(request)
        b = get_object_or_404(Booking, id=id)
        if request.user.id not in (b.student_id, b.tutor_id):
            return problem(403, "NOT_PARTICIPANT", detail="Must be booking participant", request=request)
        resp = HttpResponse(content_type="text/calendar")
        resp["Content-Disposition"] = f"attachment; filename=booking_{id}.ics"
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Limify//Booking//EN",
            "X-WR-TIMEZONE:UTC",
            "BEGIN:VEVENT",
            f"UID:{b.id}",
            f"DTSTART:{b.start_at.strftime('%Y%m%dT%H%M%SZ')}",
            f"DTEND:{b.end_at.strftime('%Y%m%dT%H%M%SZ')}",
            f"SUMMARY:{b.subject_name}",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
        resp.write("\r\n".join(lines))
        return resp


class BookingConfirmView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "booking_action"

    @transaction.atomic
    @extend_schema(request=None, responses={200: OpenApiResponse(description="Booking confirmed")}, summary="Confirm booking (idempotent)")
    def post(self, request, id: str):
        return booking_deprecated_response(request)
        # Idempotency via header (10 minutes)
        idem = request.headers.get("Idempotency-Key")
        if idem:
            key = f"idem:booking-confirm:{id}:{request.user.id}:{idem}"
            if cache.get(key):
                return Response({"ok": True})
        # Lock the row to avoid race
        try:
            b = Booking.objects.select_for_update().get(id=id, tutor_id=request.user.id)
        except Booking.DoesNotExist:
            return problem(404, "BOOKING_NOT_FOUND", request=request)
        if b.status not in [Booking.Status.PENDING_PAYMENT, Booking.Status.REQUESTED]:
            return problem(400, "INVALID_STATE", request=request)
        # naive conflict check: any confirmed overlapping booking
        overlap = Booking.objects.filter(
            tutor_id=request.user.id,
            status=Booking.Status.CONFIRMED,
            start_at__lt=b.end_at,
            end_at__gt=b.start_at,
        ).exists()
        if overlap:
            return problem(409, "BOOKING_CONFLICT", request=request)
        b.status = Booking.Status.CONFIRMED
        b.save(update_fields=["status", "updated_at"])
        AuditLog.write("booking.confirm", user=request.user, entity="booking", entity_id=str(b.id))
        if idem:
            cache.set(key, True, timeout=600)
        return Response({"ok": True})


class BookingCancelView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "booking_action"

    @transaction.atomic
    @extend_schema(request=None, responses={200: OpenApiResponse(description="Booking canceled"), 409: OpenApiResponse(description="Conflict")}, summary="Cancel booking (idempotent, participant-only)")
    def post(self, request, id: str):
        return booking_deprecated_response(request)
        # Idempotency
        idem = request.headers.get("Idempotency-Key")
        cache_key = None
        if idem:
            cache_key = f"idem:booking-cancel:{id}:{request.user.id}:{idem}"
            cached = cache.get(cache_key)
            if cached:
                return Response(cached)
        try:
            b = Booking.objects.select_for_update().get(id=id)
        except Booking.DoesNotExist:
            return problem(404, "BOOKING_NOT_FOUND", request=request)
        # Participant check
        if request.user.id not in (b.student_id, b.tutor_id):
            return problem(403, "NOT_PARTICIPANT", detail="Must be booking participant", request=request)
        if b.status not in [Booking.Status.CONFIRMED, Booking.Status.REQUESTED]:
            return problem(400, "INVALID_STATE", request=request)

        # Determine side and refund hint
        refund_hint = None
        if request.user.id == b.student_id:
            now = timezone.now()
            hours = (b.start_at - now).total_seconds() / 3600.0
            if hours >= 24:
                refund_hint = "full"
            elif hours >= 6:
                refund_hint = "partial"
            else:
                refund_hint = "none"
            b.cancel_reason = Booking.CancelReason.STUDENT_CANCELED
            AuditLog.write("booking.cancel.student", user=request.user, entity="booking", entity_id=str(b.id), meta={"refund_hint": refund_hint})
        else:
            b.cancel_reason = Booking.CancelReason.TUTOR_REJECTED
            AuditLog.write("booking.cancel.tutor", user=request.user, entity="booking", entity_id=str(b.id))
        b.status = Booking.Status.CANCELED
        b.save(update_fields=["status", "cancel_reason", "updated_at"])
        resp = {"status": b.status, **({"refund_hint": refund_hint} if refund_hint is not None else {})}
        if cache_key:
            cache.set(cache_key, resp, timeout=600)
        return Response(resp)


class StudentBookingCancelView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    @extend_schema(request=None, responses={200: OpenApiResponse(description="Student booking canceled")}, summary="Student cancel booking")
    def post(self, request, id: str):
        return booking_deprecated_response(request)
        try:
            b = Booking.objects.select_for_update().get(id=id, student_id=request.user.id)
        except Booking.DoesNotExist:
            return problem(404, "BOOKING_NOT_FOUND", request=request)
        if b.status not in [Booking.Status.CONFIRMED, Booking.Status.PENDING_PAYMENT, Booking.Status.REQUESTED]:
            return problem(400, "INVALID_STATE", request=request)
        # Basic policy hint (placeholder): if > 24h, full refund; 24-6h 50%; <6h 0%
        import math
        now = timezone.now()
        hours = (b.start_at - now).total_seconds() / 3600.0
        if hours >= 24:
            refund_hint = "full"
        elif hours >= 6:
            refund_hint = "partial"
        else:
            refund_hint = "none"
        b.status = Booking.Status.CANCELED
        b.cancel_reason = Booking.CancelReason.STUDENT_CANCELED
        b.save(update_fields=["status", "cancel_reason", "updated_at"])
        AuditLog.write("booking.cancel.student", user=request.user, entity="booking", entity_id=str(b.id), meta={"refund_hint": refund_hint})
        return Response({"status": b.status, "refund_hint": refund_hint})


class BookingRescheduleView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    @extend_schema(
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiResponse(description="Rescheduled lesson summary"), 403: OpenApiResponse(description="Forbidden"), 409: OpenApiResponse(description="Booking conflict")},
        summary="Reschedule booking (idempotent, participant-only)"
    )
    def post(self, request, id: str):
        return booking_deprecated_response(request)
        # Body: { start_at: ISO } (MVP placeholder)
        new_start = request.data.get("start_at")
        if not new_start:
            raise ValidationError({"code": "VALIDATION_ERROR", "start_at": ["This field is required."]})
        # Idempotency (10 minutes)
        idem = request.headers.get("Idempotency-Key")
        cache_key = None
        if idem:
            cache_key = f"idem:booking-reschedule:{id}:{request.user.id}:{idem}"
            cached = cache.get(cache_key)
            if cached:
                return Response(cached, status=200)
        try:
            b = Booking.objects.select_for_update().get(id=id)
        except Booking.DoesNotExist:
            return problem(404, "BOOKING_NOT_FOUND", request=request)
        # Participant check
        if request.user.id not in (b.student_id, b.tutor_id):
            return problem(403, "NOT_PARTICIPANT", detail="Must be booking participant", request=request)
        # Simple validation: only confirmed/pending can be rescheduled and new start must be in future
        if b.status not in [Booking.Status.CONFIRMED, Booking.Status.REQUESTED]:
            return problem(400, "INVALID_STATE", request=request)
        try:
            from zoneinfo import ZoneInfo
            ns = timezone.datetime.fromisoformat(new_start)
            if ns.tzinfo is None:
                ns = ns.replace(tzinfo=ZoneInfo("UTC"))
        except Exception:
            raise ValidationError({"code": "INVALID_DATETIME", "start_at": ["Invalid datetime."]})
        if ns <= timezone.now():
            raise ValidationError({"code": "START_IN_PAST", "start_at": ["Datetime must be in the future."]})
        # Compute new end keeping duration
        dur = b.duration_min
        new_end = ns + timezone.timedelta(minutes=dur)

        # Conflict checks: tutor and student overlapping confirmed/in_progress
        conflict_q = Booking.objects.filter(
            start_at__lt=new_end,
            end_at__gt=ns,
        ).exclude(id=b.id)
        tutor_conflict = conflict_q.filter(
            tutor_id=b.tutor_id,
            status__in=[Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS],
        ).exists()
        if tutor_conflict:
            return problem(
                409,
                "BOOKING_CONFLICT",
                detail="Overlaps with tutor's other lesson.",
                request=request,
                fields={"start_at": ["overlaps"]},
            )
        student_conflict = conflict_q.filter(
            student_id=b.student_id,
            status__in=[Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS],
        ).exists()
        if student_conflict:
            return problem(
                409,
                "BOOKING_CONFLICT",
                detail="Overlaps with your other lesson.",
                request=request,
                fields={"start_at": ["overlaps"]},
            )

        # Apply changes and approval workflow
        b.start_at = ns
        b.end_at = new_end
        if b.status == Booking.Status.CONFIRMED:
            # Require tutor approval again after student moves a confirmed lesson
            b.status = Booking.Status.REQUESTED
        b.save(update_fields=["start_at", "end_at", "updated_at"])
        AuditLog.write("booking.reschedule.student", user=request.user, entity="booking", entity_id=str(b.id))
        resp = {"id": str(b.id), "status": b.status, "start_at": b.start_at.isoformat(), "end_at": b.end_at.isoformat()}
        if cache_key:
            cache.set(cache_key, resp, timeout=600)
        return Response(resp)


class BookingReceiptView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={200: OpenApiResponse(description="Receipt link or file")}, summary="Get receipt for booking")
    def get(self, request, id: str):
        return booking_deprecated_response(request)
        try:
            b = Booking.objects.get(id=id)
        except Booking.DoesNotExist:
            return problem(404, "BOOKING_NOT_FOUND", request=request)
        if request.user.id not in (b.student_id, b.tutor_id):
            return problem(403, "NOT_PARTICIPANT", detail="Must be booking participant", request=request)
        # Placeholder: return JSON with URL (could stream file in future)
        # Only available if any payment is paid/captured/settled
        has_receipt = b.payments.filter(status__in=[Payment.Status.PAID, Payment.Status.CAPTURED, Payment.Status.SETTLED]).exists()
        if not has_receipt:
            return problem(409, "RECEIPT_UNAVAILABLE", request=request)
        return Response({"receipt_url": f"https://files.limify.uz/receipts/{id}.pdf"})


class BookingMaterialPresignView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'uploads_presign'

    @extend_schema(
        summary="Presign upload URL for a booking material (private)",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string"},
                    "contentType": {"type": "string"},
                    "contentLength": {"type": "integer"},
                },
                "required": ["filename", "contentType", "contentLength"],
            }
        },
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request, id: str):
        return booking_deprecated_response(request)
        b = get_object_or_404(Booking, id=id)
        if request.user.id != b.tutor_id:
            return problem(403, "FORBIDDEN", detail="Forbidden", request=request)

        filename = request.data.get("filename") or "file"
        content_type = request.data.get("contentType")
        content_length = int(request.data.get("contentLength") or 0)
        if not content_type or content_length <= 0:
            raise ValidationError({"code": "VALIDATION_ERROR", "contentType": ["Required"], "contentLength": ["Required"]})

        max_mb = getattr(settings, 'UPLOAD_MAX_SIZE_MB', 200)
        if content_length > max_mb * 1024 * 1024:
            return problem(413, "FILE_TOO_LARGE", detail=f"Max size is {max_mb} MB", request=request)

        safe_name = sanitize_filename(filename)
        key = build_key("private", "bookings", str(b.id), "materials", str(uuid.uuid4()), safe_name)

        cache_control = 'private, max-age=0, no-cache'
        sse = settings.AWS_SSE or None
        expires = getattr(settings, 'PRESIGNED_EXPIRES_SEC', 600)
        upload_url = generate_presigned_s3_put(
            key=key,
            content_type=content_type,
            content_length=content_length,
            expires=expires,
            cache_control=cache_control,
            sse='AES256' if (sse and sse.upper() in {'SSE-S3', 'AES256'}) else None,
        )
        if not upload_url:
            return problem(500, "INTERNAL_SERVER_ERROR", detail="presign_failed", request=request)

        try:
            AuditLog.write(
                "booking.material.upload.presign",
                user=request.user,
                entity="booking",
                entity_id=str(b.id),
                meta={"filename": safe_name, "size": content_length, "contentType": content_type},
            )
        except Exception:
            pass

        return Response({"uploadUrl": upload_url, "key": key, "expiresIn": expires})


class BookingMaterialsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="List booking materials", responses={200: OpenApiTypes.OBJECT})
    def get(self, request, id: str):
        return booking_deprecated_response(request)
        b = get_object_or_404(Booking, id=id)
        if request.user.id not in (b.student_id, b.tutor_id):
            return problem(403, "NOT_PARTICIPANT", detail="Must be booking participant", request=request)

        items = []
        for m in b.materials.all():
            items.append({
                "id": str(m.id),
                "label": m.label or "",
                "contentType": m.content_type or "",
                "sizeBytes": int(m.size_bytes or 0),
                "createdAt": m.created_at.isoformat(),
            })
        return list_response(items=items)

    @extend_schema(
        summary="Attach a booking material after upload",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "label": {"type": "string"},
                    "contentType": {"type": "string"},
                    "sizeBytes": {"type": "integer"},
                },
                "required": ["key"],
            }
        },
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request, id: str):
        return booking_deprecated_response(request)
        b = get_object_or_404(Booking, id=id)
        if request.user.id != b.tutor_id:
            return problem(403, "FORBIDDEN", detail="Forbidden", request=request)

        key = request.data.get("key")
        if not key:
            raise ValidationError({"code": "VALIDATION_ERROR", "key": ["This field is required."]})

        expected_prefix = build_key("private", "bookings", str(b.id), "materials") + "/"
        if not str(key).startswith(expected_prefix):
            raise ValidationError({"code": "VALIDATION_ERROR", "key": ["Invalid key"]})

        label = request.data.get("label") or ""
        content_type = request.data.get("contentType") or ""
        try:
            size_bytes = int(request.data.get("sizeBytes") or 0)
        except Exception:
            size_bytes = 0

        m = BookingMaterial.objects.create(
            booking=b,
            uploader=request.user,
            label=label,
            key=key,
            content_type=content_type,
            size_bytes=size_bytes,
        )

        try:
            AuditLog.write(
                "booking.material.attach",
                user=request.user,
                entity="booking",
                entity_id=str(b.id),
                meta={"materialId": str(m.id), "key": key},
            )
        except Exception:
            pass

        return Response({
            "id": str(m.id),
            "label": m.label or "",
            "contentType": m.content_type or "",
            "sizeBytes": int(m.size_bytes or 0),
            "createdAt": m.created_at.isoformat(),
        })


class BookingMaterialDownloadPresignView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'uploads_presign'

    @extend_schema(summary="Presign download URL for a booking material (private)", responses={200: OpenApiTypes.OBJECT})
    def get(self, request, booking_id: str, material_id: str):
        return booking_deprecated_response(request)
        b = get_object_or_404(Booking, id=booking_id)
        if request.user.id not in (b.student_id, b.tutor_id):
            return problem(403, "NOT_PARTICIPANT", detail="Must be booking participant", request=request)

        m = get_object_or_404(BookingMaterial, id=material_id, booking_id=b.id)
        expires = getattr(settings, 'PRESIGNED_EXPIRES_SEC', 600)
        url = generate_presigned_s3_url(key=m.key, expires=expires)
        if not url:
            return problem(500, "INTERNAL_SERVER_ERROR", detail="presign_failed", request=request)

        try:
            AuditLog.write(
                "booking.material.download.presign",
                user=request.user,
                entity="booking",
                entity_id=str(b.id),
                meta={"materialId": str(m.id)},
            )
        except Exception:
            pass

        return Response({"url": url, "expiresIn": expires})


class TutorStatsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: OpenApiResponse(description="Tutor KPI stats")})
    def get(self, request):
        return booking_deprecated_response(request)
        uid = request.user.id
        now = timezone.now()
        # Today’s Lessons
        try:
            tp = TutorProfile.objects.get(user_id=uid)
            tzinfo = ZoneInfo(tp.timezone or "UTC")
        except Exception:
            tzinfo = ZoneInfo("UTC")
        now_local = now.astimezone(tzinfo)
        start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(ZoneInfo("UTC"))
        end_local = start_local + timezone.timedelta(days=1)
        todays = Booking.objects.filter(tutor_id=uid, status__in=[Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS], start_at__gte=start_local, start_at__lt=end_local).count()
        pending = Booking.objects.filter(tutor_id=uid, status__in=[Booking.Status.REQUESTED, Booking.Status.PENDING_PAYMENT]).count()
        # This Week (earnings): sum paid/captured/settled this calendar week
        week_start = now_local - timezone.timedelta(days=now_local.weekday())
        week_start_utc = week_start.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(ZoneInfo("UTC"))
        week_end_utc = week_start_utc + timezone.timedelta(days=7)
        week_earn = Payment.objects.filter(tutor_id=uid, status__in=[Payment.Status.PAID, Payment.Status.CAPTURED, Payment.Status.SETTLED], created_at__gte=week_start_utc, created_at__lt=week_end_utc).aggregate(s=Sum("amount_minor_uzs")).get("s") or 0
        # Acceptance Rate: last 30 days
        span_start = now - timezone.timedelta(days=30)
        total_requests = Booking.objects.filter(tutor_id=uid, created_at__gte=span_start).filter(status__in=[Booking.Status.REQUESTED, Booking.Status.PENDING_PAYMENT, Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS, Booking.Status.COMPLETED]).count()
        accepted = Booking.objects.filter(tutor_id=uid, created_at__gte=span_start).filter(status__in=[Booking.Status.PENDING_PAYMENT, Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS, Booking.Status.COMPLETED]).count()
        acc_rate = int(round((accepted / total_requests) * 100)) if total_requests else 0
        return Response({
            "todaysLessons": todays,
            "pendingRequests": pending,
            "thisWeekUZS": week_earn,
            "acceptanceRate": acc_rate,
        })


class TutorSchedulePerformanceView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: OpenApiResponse(description="Tutor performance & monthly overview")})
    def get(self, request):
        return booking_deprecated_response(request)
        uid = request.user.id
        now = timezone.now()
        # Performance (last 30 days)
        span_start = now - timezone.timedelta(days=30)
        total_requests = Booking.objects.filter(tutor_id=uid, created_at__gte=span_start).count()
        accepted = Booking.objects.filter(tutor_id=uid, created_at__gte=span_start).filter(status__in=[Booking.Status.PENDING_PAYMENT, Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS, Booking.Status.COMPLETED]).count()
        acc_rate = int(round((accepted / total_requests) * 100)) if total_requests else 0
        confirmed = Booking.objects.filter(tutor_id=uid, created_at__gte=span_start, status__in=[Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS, Booking.Status.COMPLETED]).count()
        completed = Booking.objects.filter(tutor_id=uid, created_at__gte=span_start, status=Booking.Status.COMPLETED).count()
        completion_rate = int(round((completed / confirmed) * 100)) if confirmed else 0
        no_show_rate = 0  # Placeholder; no-show tracking not implemented
        avg_rating = None  # Reviews not implemented

        # Monthly overview (current month)
        try:
            tp = TutorProfile.objects.get(user_id=uid)
            tzinfo = ZoneInfo(tp.timezone or "UTC")
        except Exception:
            tzinfo = ZoneInfo("UTC")
        now_local = now.astimezone(tzinfo)
        month_start_local = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        next_month = (month_start_local + timezone.timedelta(days=32)).replace(day=1)
        month_start_utc = month_start_local.astimezone(ZoneInfo("UTC"))
        next_month_utc = next_month.astimezone(ZoneInfo("UTC"))
        total_lessons = Booking.objects.filter(tutor_id=uid, start_at__gte=month_start_utc, start_at__lt=next_month_utc, status__in=[Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS, Booking.Status.COMPLETED]).count()
        active_students = Booking.objects.filter(tutor_id=uid, start_at__gte=month_start_utc, start_at__lt=next_month_utc).values("student_id").distinct().count()
        new_bookings = Booking.objects.filter(tutor_id=uid, created_at__gte=month_start_utc, created_at__lt=next_month_utc).count()
        earnings = Payment.objects.filter(tutor_id=uid, status__in=[Payment.Status.PAID, Payment.Status.CAPTURED, Payment.Status.SETTLED], created_at__gte=month_start_utc, created_at__lt=next_month_utc).aggregate(s=Sum("amount_minor_uzs")).get("s") or 0

        return Response({
            "performance": {
                "acceptanceRate": acc_rate,
                "noShowRate": no_show_rate,
                "completionRate": completion_rate,
                "averageRating": avg_rating,
            },
            "monthlyOverview": {
                "totalLessons": total_lessons,
                "activeStudents": active_students,
                "newBookings": new_bookings,
                "totalEarningsUZS": earnings,
            }
        })


class TutorBookingsExportView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: OpenApiResponse(description="CSV export of tutor bookings")})
    def get(self, request):
        return booking_deprecated_response(request)
        scope = request.GET.get("scope", "currentView")
        status_q = request.GET.get("status")
        date_from = request.GET.get("from")
        date_to = request.GET.get("to")
        qterm = request.GET.get("q")
        qs = Booking.objects.filter(tutor_id=request.user.id)
        if status_q:
            if status_q == "pending":
                qs = qs.filter(status__in=[Booking.Status.REQUESTED, Booking.Status.PENDING_PAYMENT])
            elif status_q == "history":
                qs = qs.filter(status__in=[Booking.Status.COMPLETED, Booking.Status.CANCELED, Booking.Status.REFUNDED])
            else:
                qs = qs.filter(status=status_q)
        if date_from:
            try:
                qs = qs.filter(start_at__gte=timezone.datetime.fromisoformat(date_from))
            except Exception:
                pass
        if date_to:
            try:
                qs = qs.filter(start_at__lte=timezone.datetime.fromisoformat(date_to))
            except Exception:
                pass
        if qterm:
            qs = qs.filter(Q(subject_name__icontains=qterm) | Q(student__first_name__icontains=qterm) | Q(student__last_name__icontains=qterm))
        # CSV build
        import csv
        from io import StringIO
        buf = StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "studentId", "subject", "startAtUTC", "endAtUTC", "durationMin", "priceMinor", "currency", "status"])
        for b in qs.order_by("-start_at")[:5000]:
            writer.writerow([str(b.id), b.student_id, b.subject_name, b.start_at.isoformat(), b.end_at.isoformat(), b.duration_min, b.price_minor_uzs, b.currency, b.status])
        csv_data = buf.getvalue()
        resp = HttpResponse(csv_data, content_type="text/csv")
        from datetime import date as _date
        resp['Content-Disposition'] = f'attachment; filename="bookings_{scope}_{_date.today().isoformat()}.csv"'
        return resp


class BookingExportSingleView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: OpenApiResponse(description="CSV export for single booking")})
    def get(self, request, id: str):
        return booking_deprecated_response(request)
        try:
            b = Booking.objects.get(id=id)
        except Booking.DoesNotExist:
            return problem(404, "BOOKING_NOT_FOUND", request=request)
        if request.user.id not in (b.student_id, b.tutor_id):
            return problem(403, "NOT_PARTICIPANT", detail="Must be booking participant", request=request)
        import csv
        from io import StringIO
        buf = StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "studentId", "tutorId", "subject", "startAtUTC", "endAtUTC", "durationMin", "priceMinor", "currency", "status"])
        writer.writerow([str(b.id), b.student_id, b.tutor_id, b.subject_name, b.start_at.isoformat(), b.end_at.isoformat(), b.duration_min, b.price_minor_uzs, b.currency, b.status])
        csv_data = buf.getvalue()
        resp = HttpResponse(csv_data, content_type="text/csv")
        resp['Content-Disposition'] = f'attachment; filename="booking_{id}.csv"'
        return resp
