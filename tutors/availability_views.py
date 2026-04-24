from datetime import timedelta, date as date_cls
from zoneinfo import ZoneInfo
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework import status
from core.response import list_response, paginated_response
from django.shortcuts import get_object_or_404
from django.db import transaction
from .models import (
    TutorProfile,
    TutorAvailabilityRule,
    TutorAvailabilityException,
    TutorAvailabilityDay,
    TutorAvailabilitySettings,
    TutorQuickSettings,
)
from .availability_serializers import (
    AvailabilityTemplateSerializer,
    ExceptionUpsertSerializer,
    AvailabilityQuerySerializer,
    ExceptionsListQuerySerializer,
    QuickSettingsSerializer,
    TimeOffCreateSerializer,
    TimeOffItemSerializer,
    TimeOffUpdateSerializer,
    TimeOffQuerySerializer,
    SlotsOutSerializer,
)
from .availability import generate_slots
from drf_spectacular.utils import extend_schema
from drf_spectacular.types import OpenApiTypes
from booking.models import Booking
from django.utils import timezone
from dashboard.permissions import IsTutor
from authapp.models import AuditLog
from .models import TutorTimeOff

# Booking states that should block slots as booked
BOOKED_STATES = [Booking.Status.CONFIRMED, Booking.Status.PENDING_PAYMENT]


class MeAvailabilityTemplateView(APIView):
    """GET/PUT weekly template and general settings with optimistic versioning."""
    permission_classes = [IsAuthenticated, IsTutor]
    throttle_scope = "availability_write"

    @extend_schema(responses=AvailabilityTemplateSerializer, summary="Get availability template & settings")
    def get(self, request):
        tp = get_object_or_404(TutorProfile, user=request.user)
        settings = getattr(tp, "availability_settings", None)
        if settings is None:
            settings = TutorAvailabilitySettings.objects.create(tutor=tp)
        # days
        days = {}
        flags = {d.weekday: d.active for d in TutorAvailabilityDay.objects.filter(tutor=tp)}
        for wd in range(0, 7):
            active = flags.get(wd, True)
            windows = [
                {"start": r.start_time.strftime("%H:%M"), "end": r.end_time.strftime("%H:%M")}
                for r in TutorAvailabilityRule.objects.filter(tutor=tp, weekday=wd).order_by("start_time")
            ]
            days[str(wd)] = {"active": active, "windows": windows}
        return Response({
            "timeZone": tp.timezone,
            "maxAdvanceDays": settings.max_advance_days,
            "defaultLessonDuration": settings.default_lesson_duration,
            "breakBetweenMinutes": settings.break_between_minutes,
            "days": days,
            "version": settings.version,
            "updatedAt": settings.updated_at,
        })

    @transaction.atomic
    @extend_schema(request=AvailabilityTemplateSerializer, responses={200: OpenApiTypes.OBJECT}, summary="Update template & settings (optimistic version, idempotent)")
    def put(self, request):
        tp = get_object_or_404(TutorProfile, user=request.user)
        s = AvailabilityTemplateSerializer(data=request.data)
        if not s.is_valid():
            return Response({"code": "VALIDATION_ERROR", "fields": s.errors}, status=422)
        v = s.validated_data

        settings = getattr(tp, "availability_settings", None)
        if settings is None:
            settings = TutorAvailabilitySettings.objects.create(tutor=tp)
        # optimistic check
        client_ver = v.get("version")
        if client_ver is not None and client_ver != settings.version:
            return Response({
                "detail": "VERSION_CONFLICT",
                "code": "VERSION_CONFLICT",
            }, status=409)

        # Idempotency-Key support to absorb duplicate saves (10 min)
        idem = request.headers.get("Idempotency-Key")
        cache_key = None
        if idem:
            from django.core.cache import cache
            cache_key = f"idem:avail-template:{tp.user_id}:{idem}:{settings.version}"
            if cache.get(cache_key):
                return Response({"ok": True, "version": settings.version, "updatedAt": settings.updated_at})

        # update timezone
        if v.get("timeZone"):
            tp.timezone = v["timeZone"]
            tp.save(update_fields=["timezone"])

        # update settings
        settings.max_advance_days = v["maxAdvanceDays"]
        settings.default_lesson_duration = v["defaultLessonDuration"]
        settings.break_between_minutes = v["breakBetweenMinutes"]
        settings.version += 1
        settings.save()

        # replace flags and rules
        TutorAvailabilityDay.objects.filter(tutor=tp).delete()
        TutorAvailabilityRule.objects.filter(tutor=tp).delete()
        for wd_str, cfg in v["days"].items():
            wd = int(wd_str)
            TutorAvailabilityDay.objects.create(tutor=tp, weekday=wd, active=cfg["active"])
            for it in cfg["windows"]:
                TutorAvailabilityRule.objects.create(
                    tutor=tp, weekday=wd, start_time=it["start"], end_time=it["end"]
                )

        # compute affected bookings (informational)
        # current and future pending/confirmed that may fall outside new windows are just returned as ids
        affected = []
        now = timezone.now()
        future_bkgs = Booking.objects.filter(tutor_id=tp.user_id, start_at__gte=now,
                                             status__in=[Booking.Status.CONFIRMED, Booking.Status.PENDING_PAYMENT])
        # simplistic approach: return count only for now
        affected_count = future_bkgs.count()
        AuditLog.write(
            "tutor.availability.template.update",
            user=request.user,
            entity="tutor_profile",
            entity_id=str(tp.user_id),
            meta={"version": settings.version},
        )
        if cache_key:
            cache.set(cache_key, True, 600)
        # cache bust for slots
        try:
            from django.core.cache import cache
            cache.set(f"slots:rev:{tp.user_id}", timezone.now().isoformat(), 86400)
        except Exception:
            pass
        return Response({"ok": True, "version": settings.version, "updatedAt": settings.updated_at, "affectedBookings": {"count": affected_count}})


class MeAvailabilityExceptionsView(APIView):
    """POST add exception; DELETE remove all exceptions for a date"""
    permission_classes = [IsAuthenticated, IsTutor]

    throttle_scope = "exceptions_write"

    @transaction.atomic
    @extend_schema(request=ExceptionUpsertSerializer, responses={200: OpenApiTypes.OBJECT}, summary="Upsert special day exception (deprecated)")
    def post(self, request):
        tp = get_object_or_404(TutorProfile, user=request.user)
        s = ExceptionUpsertSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data

        # remove existing exceptions for that date and re-add
        TutorAvailabilityException.objects.filter(tutor=tp, date=v["date"]).delete()

        if v["isOpen"]:
            for it in v.get("windows", []):
                TutorAvailabilityException.objects.create(
                    tutor=tp, date=v["date"], is_open=True,
                    start_time=it["start"], end_time=it["end"]
                )
        else:
            # close full day OR close intervals
            windows = v.get("windows")
            if not windows:
                TutorAvailabilityException.objects.create(tutor=tp, date=v["date"], is_open=False)
            else:
                for it in windows:
                    TutorAvailabilityException.objects.create(
                        tutor=tp, date=v["date"], is_open=False,
                        start_time=it["start"], end_time=it["end"]
                    )
        AuditLog.write(
            "tutor.availability.exception.upsert",
            user=request.user,
            entity="tutor_profile",
            entity_id=str(tp.user_id),
            meta={"date": str(v["date"])},
        )
        resp = Response({"ok": True})
        resp["Deprecation"] = "true"
        resp["Link"] = "<https://docs.limify.uz/deprecations/availability-exceptions>; rel=deprecation"
        return resp

    @transaction.atomic
    @extend_schema(parameters=[], responses={200: OpenApiTypes.OBJECT}, summary="Delete exceptions for date")
    def delete(self, request):
        # ?date=2025-09-05
        tp = get_object_or_404(TutorProfile, user=request.user)
        date_str = request.GET.get("date")
        if not date_str:
            return Response({"detail": "date required"}, status=400)
        try:
            y, m, d = [int(x) for x in date_str.split("-")]
            dt = date_cls(y, m, d)
        except Exception:
            return Response({"detail": "invalid date"}, status=400)
        TutorAvailabilityException.objects.filter(tutor=tp, date=dt).delete()
        AuditLog.write(
            "tutor.availability.exception.delete",
            user=request.user,
            entity="tutor_profile",
            entity_id=str(tp.user_id),
            meta={"date": str(dt)},
        )
        resp = Response({"ok": True})
        resp["Deprecation"] = "true"
        resp["Link"] = "<https://docs.limify.uz/deprecations/availability-exceptions>; rel=deprecation"
        return resp

    @extend_schema(parameters=[ExceptionsListQuerySerializer], responses={200: OpenApiTypes.OBJECT}, summary="List exceptions in range")
    def get(self, request):
        tp = get_object_or_404(TutorProfile, user=request.user)
        s = ExceptionsListQuerySerializer(data=request.GET)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        items = []
        cur = v["dateFrom"]
        while cur <= v["dateTo"]:
            excs = list(TutorAvailabilityException.objects.filter(tutor=tp, date=cur))
            if excs:
                open_windows = [
                    {"start": e.start_time.strftime("%H:%M"), "end": e.end_time.strftime("%H:%M")}
                    for e in excs if e.is_open and e.start_time and e.end_time
                ]
                items.append({
                    "date": cur.isoformat(),
                    "isOpen": any(e.is_open for e in excs),
                    "windows": open_windows,
                })
            cur += timedelta(days=1)
        resp = list_response(items=items)
        resp["Deprecation"] = "true"
        resp["Link"] = "<https://docs.limify.uz/deprecations/availability-exceptions>; rel=deprecation"
        return resp


class MeAvailabilitySlotsView(APIView):
    """GET own slots (useful for preview in dashboard)"""
    permission_classes = [IsAuthenticated, IsTutor]

    @extend_schema(parameters=[], responses=SlotsOutSerializer, summary="Preview own slots (local TZ)")
    def get(self, request):
        tp = get_object_or_404(TutorProfile, user=request.user)
        s = AvailabilityQuerySerializer(data=request.GET)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        # Generate base slots
        slots = generate_slots(tp, v["dateFrom"], v["dateTo"], v.get("slotMinutes"), return_local=True)
        # Enrich with status: available | booked | break
        # Rules:
        # - if quick-settings.enabled == False => mark everything as break
        # - apply minAdvanceHours from quick-settings (hide those in the past window)
        # - booked windows from Booking overlap => booked
        # - time-off ranges => break
        from .models import TutorQuickSettings
        from booking.models import Booking
        from django.utils.dateparse import parse_datetime
        from django.utils import timezone
        from zoneinfo import ZoneInfo

        qs = getattr(tp, "quick_settings", None)
        enabled = True
        min_adv_hours = None
        if qs is not None:
            enabled = bool(qs.enabled)
            min_adv_hours = qs.min_advance_hours

        # Collect bookings in range
        start_iso = slots[0]["start"] if slots else None
        end_iso = slots[-1]["end"] if slots else None
        booked = []
        if start_iso and end_iso:
            start_dt = parse_datetime(start_iso)
            end_dt = parse_datetime(end_iso)
            BOOKED_STATES = [Booking.Status.CONFIRMED, Booking.Status.PENDING_PAYMENT]
            bqs = Booking.objects.filter(
                tutor_id=tp.user_id,
                start_at__lt=end_dt,
                end_at__gt=start_dt,
                status__in=BOOKED_STATES
            ).values_list("start_at", "end_at")
            booked = list(bqs)

        # Collect time-off ranges if model exists
        time_off = []
        try:
            from .time_off import get_time_off_ranges
            time_off = get_time_off_ranges(tp, v["dateFrom"], v["dateTo"])  # list of (start,end) UTC
        except Exception:
            time_off = []

        now = timezone.now()
        # Annotate
        for s in slots:
            st = parse_datetime(s["start"])  # local tz-aware
            en = parse_datetime(s["end"])    # local tz-aware
            status_val = "available"
            if not enabled:
                status_val = "break"
            # min advance (from quick settings)
            if status_val == "available" and min_adv_hours is not None:
                if st.astimezone(ZoneInfo("UTC")) < now + timezone.timedelta(hours=min_adv_hours):
                    status_val = "break"
            # time-off overlap
            if status_val == "available" and any(to_s < en.astimezone(ZoneInfo("UTC")) and st.astimezone(ZoneInfo("UTC")) < to_e for to_s, to_e in time_off):
                status_val = "break"
            # booking overlap
            if status_val == "available":
                buf_min = getattr(getattr(tp, "quick_settings", None), "buffer_between_minutes", None)
                if buf_min is None:
                    buf_min = getattr(getattr(tp, "availability_settings", None), "break_between_minutes", 0)
                buf = timezone.timedelta(minutes=buf_min or 0)
                st_utc = st.astimezone(ZoneInfo("UTC"))
                en_utc = en.astimezone(ZoneInfo("UTC"))
                for b_s, b_e in booked:
                    if b_s < en_utc and st_utc < b_e:
                        status_val = "booked"
                        break
                    # apply buffer around booking
                    if status_val == "available":
                        near_after = 0 <= (st_utc - b_e).total_seconds() < buf.total_seconds()
                        near_before = 0 <= (b_s - en_utc).total_seconds() < buf.total_seconds()
                        if near_after or near_before:
                            status_val = "break"
                            break
            s["status"] = status_val
        return Response({
            "timeZone": tp.timezone,
            "generatedAt": timezone.now().astimezone(ZoneInfo("UTC")).isoformat(),
            "slotMinutes": v.get("slotMinutes") or getattr(getattr(tp, "availability_settings", None), "default_lesson_duration", 60),
            "slots": slots,
        })


class PublicTutorAvailabilityView(APIView):
    """Public API for students to view tutor slots"""
    permission_classes = [AllowAny]

    @extend_schema(parameters=[], responses=SlotsOutSerializer, summary="Public tutor slots (local TZ)")
    def get(self, request, tutor_id: int):
        # Note: tutor_id here refers to AUTH_USER.id (user id), not TutorProfile.id
        tp = get_object_or_404(TutorProfile, user_id=tutor_id, status__in=["approved"])
        s = AvailabilityQuerySerializer(data=request.GET)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        from django.utils.dateparse import parse_datetime
        slots = generate_slots(tp, v["dateFrom"], v["dateTo"], v.get("slotMinutes", 30), return_local=True)
        if slots:
            start_dt = parse_datetime(slots[0]["start"]).astimezone(ZoneInfo("UTC"))
            end_dt = parse_datetime(slots[-1]["end"]).astimezone(ZoneInfo("UTC"))
            BOOKED_STATES = [Booking.Status.CONFIRMED, Booking.Status.PENDING_PAYMENT]
            booked = list(Booking.objects.filter(tutor_id=tp.user_id, start_at__lt=end_dt, end_at__gt=start_dt, status__in=BOOKED_STATES).values_list("start_at", "end_at"))
            from .time_off import get_time_off_ranges
            time_off = get_time_off_ranges(tp, v["dateFrom"], v["dateTo"]) if tp else []
            filtered = []
            for ss in slots:
                st = parse_datetime(ss["start"]).astimezone(ZoneInfo("UTC"))
                en = parse_datetime(ss["end"]).astimezone(ZoneInfo("UTC"))
                if any(b_s < en and st < b_e for b_s, b_e in booked):
                    continue
                if any(to_s < en and st < to_e for to_s, to_e in time_off):
                    continue
                filtered.append(ss)
            slots = filtered
        return Response({
            "timeZone": tp.timezone,
            "generatedAt": timezone.now().astimezone(ZoneInfo("UTC")).isoformat(),
            "slotMinutes": v.get("slotMinutes", 30),
            "slots": slots,
        })


class MeQuickSettingsView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]
    throttle_scope = "quick_settings_write"

    @extend_schema(responses=QuickSettingsSerializer, summary="Get quick settings")
    def get(self, request):
        tp = get_object_or_404(TutorProfile, user=request.user)
        qs = getattr(tp, "quick_settings", None)
        if qs is None:
            qs = TutorQuickSettings.objects.create(tutor=tp)
        out = {
            "enabled": qs.enabled,
            "autoApproveRegulars": qs.auto_approve_regulars,
            "minAdvanceHours": qs.min_advance_hours,
            "bufferBetweenLessons": qs.buffer_between_minutes,
        }
        return Response(out)

    @transaction.atomic
    @extend_schema(request=QuickSettingsSerializer, responses={200: OpenApiTypes.OBJECT}, summary="Update quick settings (idempotent)")
    def put(self, request):
        tp = get_object_or_404(TutorProfile, user=request.user)
        s = QuickSettingsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        qs = getattr(tp, "quick_settings", None)
        if qs is None:
            qs = TutorQuickSettings.objects.create(tutor=tp)
        qs.enabled = v["enabled"]
        qs.auto_approve_regulars = v["autoApproveRegulars"]
        qs.min_advance_hours = v.get("minAdvanceHours")
        qs.buffer_between_minutes = v.get("bufferBetweenLessons")
        qs.save()
        # Idempotency-Key support
        idem = request.headers.get("Idempotency-Key")
        if idem:
            from django.core.cache import cache
            if cache.get(f"idem:quick-settings:{tp.user_id}:{idem}"):
                return Response({"ok": True})
            cache.set(f"idem:quick-settings:{tp.user_id}:{idem}", True, 600)
        # cache bust for slots
        try:
            from django.core.cache import cache
            cache.set(f"slots:rev:{tp.user_id}", timezone.now().isoformat(), 86400)
        except Exception:
            pass
        AuditLog.write("tutor.quick_settings.update", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id))
        return Response({"ok": True})

    @transaction.atomic
    @extend_schema(request=QuickSettingsSerializer, responses={200: OpenApiTypes.OBJECT}, summary="Patch quick settings (partial)")
    def patch(self, request):
        tp = get_object_or_404(TutorProfile, user=request.user)
        # Allow partial update: only provided fields will be updated
        s = QuickSettingsSerializer(data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        qs = getattr(tp, "quick_settings", None)
        if qs is None:
            qs = TutorQuickSettings.objects.create(tutor=tp)
        if "enabled" in v:
            qs.enabled = v["enabled"]
        if "autoApproveRegulars" in v:
            qs.auto_approve_regulars = v["autoApproveRegulars"]
        if "minAdvanceHours" in v:
            qs.min_advance_hours = v.get("minAdvanceHours")
        if "bufferBetweenLessons" in v:
            qs.buffer_between_minutes = v.get("bufferBetweenLessons")
        qs.save()
        # Idempotency-Key support
        idem = request.headers.get("Idempotency-Key")
        if idem:
            from django.core.cache import cache
            if cache.get(f"idem:quick-settings:{tp.user_id}:{idem}"):
                return Response({"ok": True})
            cache.set(f"idem:quick-settings:{tp.user_id}:{idem}", True, 600)
        # cache bust for slots
        try:
            from django.core.cache import cache
            cache.set(f"slots:rev:{tp.user_id}", timezone.now().isoformat(), 86400)
        except Exception:
            pass
        AuditLog.write("tutor.quick_settings.patch", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id))
        return Response({"ok": True})


class TutorStatsView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    @extend_schema(responses=OpenApiTypes.OBJECT, summary="Tutor KPI stats")
    def get(self, request):
        # Basic placeholder metrics; later replace with real aggregates
        user_id = request.user.id
        total = Booking.objects.filter(tutor_id=user_id).count()
        confirmed = Booking.objects.filter(tutor_id=user_id, status=Booking.Status.CONFIRMED).count()
        pending = Booking.objects.filter(tutor_id=user_id, status=Booking.Status.PENDING_PAYMENT).count()
        booking_rate = (confirmed / total) * 100 if total else 0.0
        # naive utilization: confirmed lessons last 30 days / (days * 8 slots)
        now = timezone.now()
        last30 = now - timedelta(days=30)
        taught = Booking.objects.filter(tutor_id=user_id, status__in=[Booking.Status.CONFIRMED, Booking.Status.COMPLETED], start_at__gte=last30).count()
        utilization = min(100.0, taught * 100.0 / (30 * 8)) if taught else 0.0
        monthly_projection = taught * 0  # TODO: replace by sum of upcoming earnings
        return Response({
            "bookingRate": round(booking_rate, 2),
            "utilization": round(utilization, 2),
            "pendingCount": pending,
            "monthlyProjection": monthly_projection,
        })


class SchedulePerformanceView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    @extend_schema(responses=OpenApiTypes.OBJECT, summary="Schedule performance analytics")
    def get(self, request):
        user_id = request.user.id
        now = timezone.now()
        last30 = now - timedelta(days=30)
        qs = Booking.objects.filter(tutor_id=user_id, status__in=[Booking.Status.CONFIRMED, Booking.Status.COMPLETED], start_at__gte=last30)
        # peak hours approximation
        from collections import Counter
        from zoneinfo import ZoneInfo
        utc = ZoneInfo("UTC")
        hours = Counter([b.start_at.astimezone(utc).hour for b in qs])
        top = [h for h, _ in hours.most_common(3)]
        peak = [[f"{h:02d}:00", f"{(h+1)%24:02d}:00"] for h in top]
        # avg advance days
        advances = []
        for b in qs:
            created = b.created_at or (b.start_at - timedelta(days=1))
            advances.append((b.start_at - created).total_seconds() / 86400.0)
        avg_adv = sum(advances) / len(advances) if advances else 0.0
        util_pct = 0.0  # TODO: derive from availability windows vs. booked hours
        popular_times = [f"{h:02d}:00" for h in top]
        return Response({
            "peakHours": peak,
            "avgAdvanceDays": round(avg_adv, 2),
            "utilizationPct": round(util_pct, 2),
            "popularTimes": popular_times,
        })


class MeTimeOffView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]
    throttle_scope = "timeoff_write"

    @extend_schema(request=TimeOffCreateSerializer, responses=TimeOffItemSerializer, summary="Create time-off (vacation/break)")
    @transaction.atomic
    def post(self, request):
        tp = get_object_or_404(TutorProfile, user=request.user)
        s = TimeOffCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        # Idempotency-Key
        idem = request.headers.get("Idempotency-Key")
        if idem:
            from django.core.cache import cache
            key = f"timeoff:{tp.user_id}:{idem}"
            if cache.get(key):
                # return last created matching record
                last = TutorTimeOff.objects.filter(tutor=tp).order_by("-id").first()
                if last:
                    return Response(TimeOffItemSerializer({
                        "id": f"tof_{last.id}",
                        "type": last.type,
                        "title": last.title,
                        "reason": last.reason,
                        "startDate": last.start_date,
                        "endDate": last.end_date,
                        "createdAt": last.created_at,
                        "updatedAt": last.updated_at,
                    }).data)
        obj = TutorTimeOff.objects.create(
            tutor=tp,
            type=v["type"],
            title=v.get("title", ""),
            reason=v.get("reason", ""),
            start_date=v["startDate"],
            end_date=v["endDate"],
        )
        if idem:
            cache.set(key, True, 600)
        AuditLog.write("tutor.time_off.create", user=request.user, entity="tutor_profile", entity_id=str(tp.user_id))
        return Response({
            "id": f"tof_{obj.id}",
            "type": obj.type,
            "title": obj.title,
            "reason": obj.reason,
            "startDate": obj.start_date,
            "endDate": obj.end_date,
            "createdAt": obj.created_at,
            "updatedAt": obj.updated_at,
        }, status=201)

    @extend_schema(parameters=[TimeOffQuerySerializer], responses={200: OpenApiTypes.OBJECT}, summary="List time-off (optionally filtered by date range)")
    def get(self, request):
        tp = get_object_or_404(TutorProfile, user=request.user)
        s = TimeOffQuerySerializer(data=request.GET)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        qs = TutorTimeOff.objects.filter(tutor=tp)
        # Apply optional date filters if provided; otherwise default to a broad window
        date_from = v.get("dateFrom")
        date_to = v.get("dateTo")
        if date_from and date_to:
            qs = qs.filter(end_date__gte=date_from, start_date__lte=date_to)
        elif date_from:
            qs = qs.filter(end_date__gte=date_from)
        elif date_to:
            qs = qs.filter(start_date__lte=date_to)
        else:
            # Default window: last 6 months to next 6 months
            from datetime import date as date_cls, timedelta
            today = timezone.now().date()
            default_from = (today - timedelta(days=180))
            default_to = (today + timedelta(days=180))
            qs = qs.filter(end_date__gte=default_from, start_date__lte=default_to)
        qs = qs.order_by("start_date", "id")
        limit = v.get("limit") or 20
        limit = max(1, min(50, limit))
        cursor = v.get("cursor")
        if cursor:
            try:
                import base64, json
                raw = base64.urlsafe_b64decode(cursor.encode()).decode()
                cur = json.loads(raw)
                k1 = cur.get("k1")
                k2 = int(cur.get("k2"))
                if k1 is not None:
                    qs = qs.filter(start_date__gt=k1) | qs.filter(start_date=k1, id__gt=k2)
            except Exception:
                pass
        rows = list(qs[: limit + 1])
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = None
        if rows and has_more:
            import base64, json
            last = rows[-1]
            next_cursor = base64.urlsafe_b64encode(json.dumps({"k1": last.start_date.isoformat(), "k2": last.id}).encode()).decode()
        items = [{
            "id": f"tof_{o.id}",
            "type": o.type,
            "title": o.title,
            "reason": o.reason,
            "startDate": o.start_date,
            "endDate": o.end_date,
            "createdAt": o.created_at,
            "updatedAt": o.updated_at,
        } for o in rows]
        return paginated_response(items=items, next_cursor=next_cursor, has_more=has_more)


class MeTimeOffDetailView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    def _get_obj(self, request, id: int) -> TutorTimeOff:
        tp = get_object_or_404(TutorProfile, user=request.user)
        return get_object_or_404(TutorTimeOff, id=id, tutor=tp)

    @extend_schema(request=TimeOffUpdateSerializer, responses=TimeOffItemSerializer, summary="Update time-off item")
    @transaction.atomic
    def patch(self, request, id: int):
        obj = self._get_obj(request, id)
        s = TimeOffUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        for f_in, f_model in [("type", "type"),("title","title"),("reason","reason"),("startDate","start_date"),("endDate","end_date")]:
            if f_in in v:
                setattr(obj, f_model, v[f_in])
        if getattr(obj, "start_date") and getattr(obj, "end_date") and obj.start_date > obj.end_date:
            return Response({"detail": "startDate must be <= endDate"}, status=422)
        obj.save()
        return Response({
            "id": f"tof_{obj.id}",
            "type": obj.type,
            "title": obj.title,
            "reason": obj.reason,
            "startDate": obj.start_date,
            "endDate": obj.end_date,
            "createdAt": obj.created_at,
            "updatedAt": obj.updated_at,
        })

    @extend_schema(responses={204: None}, summary="Delete time-off item")
    @transaction.atomic
    def delete(self, request, id: int):
        obj = self._get_obj(request, id)
        obj.delete()
        AuditLog.write("tutor.time_off.delete", user=request.user, entity="tutor_profile", entity_id=str(request.user.id))
        return Response(status=204)
