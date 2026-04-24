from __future__ import annotations
from django.core.cache import cache
from django.utils import timezone
from booking.models import Booking
# NOTE: Old booking Payment model removed - tutor earnings now come from SubscriptionPayment
from students.models import StudentProfile
from tutors.models import TutorProfile
from django.db import models
from django.db.models import Count, Sum
from authapp.models import AuditLog
from notifications.models import SmsLog, Notification
from django.contrib.auth import get_user_model
from messaging.models import Conversation, Message
from reviews.models import Review
from catalog.models import Subject
from tutors.presence import get_many_online

# Group courses imports
try:
    from courses.models import (
        GroupCourse,
        CourseSubscription,
        CourseSession,
        SubscriptionPayment,
    )
    HAS_COURSES = True
except ImportError:
    HAS_COURSES = False

CACHE_TTL = 20  # seconds (between 15–30s per spec)


def _soft(block_fn):
    try:
        data = block_fn()
        return {"ok": True, "data": data}
    except Exception:
        return {"ok": False, "error": "service_unavailable"}


def get_tz_from_header(request) -> str:
    return (
        request.headers.get("X-Timezone")
        or getattr(getattr(request.user, "tutor_profile", None), "timezone", None)
        or "Asia/Tashkent"
    )


# Placeholders: wire real selectors later

def get_student_dashboard(user_id: int, tz: str) -> dict:
    cache_key = f"student-dashboard:{user_id}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    now = timezone.now()

    # Profile progress from StudentProfile
    def profile_progress():
        sp = StudentProfile.objects.filter(user_id=user_id).first()
        if not sp:
            return {"completion": 0.0, "label": "Boshlanish"}
        total = 4
        got = 0
        if (sp.first_name or sp.last_name):
            got += 1
        if sp.level:
            got += 1
        if sp.subject_slugs:
            got += 1
        if (sp.goals or "") != "":
            got += 1
        comp = round(got / total, 2)
        if comp >= 0.75:
            label = "Tayyor"
        elif comp >= 0.5:
            label = "Maqsadlar"
        elif comp >= 0.25:
            label = "Profil"
        else:
            label = "Boshlanish"
        return {"completion": comp, "label": label}

    # Next lesson
    def next_lesson():
        b = Booking.next_for_student(user_id)
        if not b:
            return None
        # joinAllowed window: start-10m .. end+15m
        now_ = timezone.now()
        join_allowed = (b.start_at - timezone.timedelta(minutes=10) <= now_ <= b.end_at + timezone.timedelta(minutes=15))
        tutor = b.tutor
        tp = getattr(tutor, "tutor_profile", None)
        avatar = getattr(tp, "avatar_url", None) or getattr(tutor, "avatar_url", None)
        # Presence for this tutor
        pres_map = get_many_online([tutor.id]) if tutor and getattr(tutor, 'id', None) else {}
        return {
            "bookingId": str(b.id),
            "subject": b.subject_name,
            "tutor": {
                "id": str(tutor.id),
                "fullName": f"{tutor.first_name} {tutor.last_name}".strip(),
                "avatarUrl": avatar,
                "isOnline": bool(pres_map.get(tutor.id, False)),
            },
            "startAtUTC": b.start_at,
            "endAtUTC": b.end_at,
            "status": b.status,
            "joinAllowed": join_allowed,
        }

    # Upcoming list (now .. now+7d, limit 5, status in confirmed|pending_payment)
    def upcoming_list():
        qs = list(Booking.upcoming_for_student(user_id, horizon_days=7, limit=5))
        items = []
        # Batch presence lookup for tutors in the upcoming list
        tutor_ids = [getattr(b.tutor, 'id', None) for b in qs if getattr(b, 'tutor', None)]
        pres_map = get_many_online(tutor_ids) if tutor_ids else {}
        for b in qs:
            tutor = b.tutor
            items.append({
                "id": str(b.id),
                "startAtUTC": b.start_at,
                "durationMin": b.duration_min,
                "subject": b.subject_name,
                "tutor": {
                    "id": str(tutor.id),
                    "fullName": f"{tutor.first_name} {tutor.last_name}".strip(),
                    "isOnline": bool(pres_map.get(tutor.id, False)),
                },
                "status": b.status,
                "label": "Tasdiqlangan" if b.status == Booking.Status.CONFIRMED else "Kutilayotgan",
            })
        return items

    # Summary cards
    def summary_cards():
        total_lessons = Booking.objects.filter(student_id=user_id).count()
        favorite_tutors = (
            Booking.objects.filter(student_id=user_id)
            .values("tutor_id")
            .distinct()
            .count()
        )
        ongoing = Booking.objects.filter(
            student_id=user_id,
            status__in=[Booking.Status.CONFIRMED, Booking.Status.IN_PROGRESS],
            start_at__lte=now,
            end_at__gte=now,
        ).count()
        avg_rating_given = 0.0  # no reviews app yet
        return {"totalLessons": total_lessons, "favoriteTutors": favorite_tutors, "ongoingLessons": ongoing, "avgRatingGiven": avg_rating_given}

    # Recommended tutors: top rated approved tutors (simple heuristic)
    def recommended_tutors():
        qs = (
            TutorProfile.objects.filter(status="approved")
            .order_by("-rating", "lessons_count")[:4]
        )
        items = []
        # Presence map for these tutors
        pres_map = get_many_online([tp.user_id for tp in qs]) if qs else {}
        for tp in qs:
            # Monthly courses only
            try:
                from courses.models import GroupCourse
                course = tp.group_courses.filter(
                    status__in=[
                        GroupCourse.Status.PUBLISHED,
                        GroupCourse.Status.IN_PROGRESS,
                        GroupCourse.Status.FULL,
                    ]
                ).select_related("subject").order_by("monthly_price_uzs").first()
            except Exception:
                course = None
            price = int(getattr(course, "monthly_price_uzs", 0) or 0)
            subject_slug = getattr(getattr(course, "subject", None), "slug", None)
            subject_name = getattr(getattr(course, "subject", None), "name", None)
            items.append({
                "id": tp.user_id,
                "fullName": f"{tp.first_name} {tp.last_name}".strip(),
                "headline": tp.headline,
                "monthlyPriceUzs": price or 0,
                "rating": float(tp.rating or 0),
                "reviewsCount": tp.reviews_count or 0,
                "avatarUrl": tp.avatar_url or None,
                "verified": (tp.kyc_status == "verified"),
                "totalStudents": tp.students_count or 0,
                "subject": ( {"slug": subject_slug, "name": subject_name} if subject_slug else None ),
                "isOnline": bool(pres_map.get(tp.user_id, False)),
            })
        return items

    # Learning progress
    def learning_progress():
        sp = StudentProfile.objects.filter(user_id=user_id).first()
        level_label_map = {
            "beginner": "Beginner",
            "elementary": "Elementary",
            "intermediate": "Intermediate",
            "advanced": "Advanced",
            "expert": "Expert",
        }
        level_label = level_label_map.get(getattr(sp, "level", None)) if sp else None
        # Current month window
        now_utc = timezone.now()
        start_month = now_utc.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if start_month.month == 12:
            next_m = start_month.replace(year=start_month.year + 1, month=1)
        else:
            next_m = start_month.replace(month=start_month.month + 1)
        completed_qs = Booking.objects.filter(student_id=user_id, status=Booking.Status.COMPLETED)
        completed_this_month = completed_qs.filter(start_at__gte=start_month, start_at__lt=next_m)
        minutes = completed_this_month.aggregate(s=Sum("duration_min"))[("s")] or 0
        hours_this_month = round((minutes or 0) / 60.0, 2)
        completed_count = completed_qs.count()
        avg_rating = 0.0  # reviews not implemented
        goals_progress = 0.0
        if sp:
            base = 0.25 if (sp.goals or "") else 0.1
            goals_progress = min(1.0, round(base + 0.05 * completed_count, 2))

        # Favorite subject: most frequent subject by completed bookings (fallback to all bookings if none completed)
        fav = None
        qs_all = Booking.objects.filter(student_id=user_id)
        qs_base = completed_qs if completed_qs.exists() else qs_all
        top = (
            qs_base
            .values("subject_slug", "subject_name")
            .annotate(c=Count("id"))
            .order_by("-c", "subject_name")
            .first()
        )
        if top:
            fav = {"slug": top.get("subject_slug"), "name": top.get("subject_name"), "count": top.get("c", 0)}
        return {
            "levelLabel": level_label,
            "hoursThisMonth": hours_this_month,
            "completedLessons": completed_count,
            "avgRating": avg_rating,
            "goalsProgress": goals_progress,
            "favoriteSubject": fav,
        }

    # Group courses for student
    def group_subscriptions():
        if not HAS_COURSES:
            return {"active": [], "upcoming": []}
        
        active_subs = CourseSubscription.objects.filter(
            student_id=user_id,
            status__in=[
                CourseSubscription.Status.ACTIVE,
                CourseSubscription.Status.TRIAL,
            ],
        ).select_related("course", "course__tutor", "course__subject")[:5]
        
        items = []
        for sub in active_subs:
            course = sub.course
            # Next session for this course
            next_session = CourseSession.objects.filter(
                course=course,
                status=CourseSession.Status.SCHEDULED,
                start_at__gte=now,
            ).order_by("start_at").first()
            
            items.append({
                "subscriptionId": str(sub.id),
                "courseId": str(course.id),
                "courseTitle": course.title,
                "subject": course.subject.name if course.subject else None,
                "tutor": {
                    "id": course.tutor.user_id,
                    "fullName": f"{course.tutor.first_name} {course.tutor.last_name}".strip(),
                },
                "status": sub.status,
                "monthsRemaining": sub.months_remaining,
                "nextSession": {
                    "id": str(next_session.id),
                    "startAt": next_session.start_at,
                    "sessionNumber": next_session.session_number,
                } if next_session else None,
            })
        
        return {"active": items, "count": len(items)}

    # Upcoming group sessions
    def upcoming_group_sessions():
        if not HAS_COURSES:
            return []
        
        # Get active subscriptions
        sub_ids = CourseSubscription.objects.filter(
            student_id=user_id,
            status__in=[
                CourseSubscription.Status.ACTIVE,
                CourseSubscription.Status.TRIAL,
            ],
        ).values_list("course_id", flat=True)
        
        sessions = CourseSession.objects.filter(
            course_id__in=sub_ids,
            status=CourseSession.Status.SCHEDULED,
            start_at__gte=now,
            start_at__lte=now + timezone.timedelta(days=7),
        ).select_related("course", "course__tutor").order_by("start_at")[:5]
        
        items = []
        for s in sessions:
            items.append({
                "sessionId": str(s.id),
                "courseTitle": s.course.title,
                "sessionNumber": s.session_number,
                "startAt": s.start_at,
                "endAt": s.end_at,
                "tutor": {
                    "id": s.course.tutor.user_id,
                    "fullName": f"{s.course.tutor.first_name} {s.course.tutor.last_name}".strip(),
                },
            })
        return items

    result = {
        "role": "student",
        "profileProgress": _soft(profile_progress),
        "summaryCards": _soft(summary_cards),
        "nextLesson": _soft(next_lesson),
        "recommendedTutors": _soft(recommended_tutors),
        "upcomingLessons": _soft(upcoming_list),
        "learningProgress": _soft(learning_progress),
        # Group courses
        "groupSubscriptions": _soft(group_subscriptions),
        "upcomingGroupSessions": _soft(upcoming_group_sessions),
        # Recent messages: prefer real chat messages; fallback to audit events
        "recentMessages": _soft(lambda: _recent_messages_for_student(user_id)),
        "tasks": _soft(lambda: [
            {"id": "complete_profile", "title": "Profilni to'ldiring", "href": "/student/settings", "done": profile_progress()["completion"] >= 0.75},
            {"id": "find_tutor", "title": "O'qituvchi toping", "href": "/find-teachers", "done": summary_cards()["totalLessons"] > 0},
            {"id": "book_lesson", "title": "Dars bron qiling", "href": "/find-teachers", "done": summary_cards()["totalLessons"] > 0},
        ]),
        "reviewsPending": _soft(lambda: _reviews_pending_for_student(user_id)),
        "notifications": _soft(lambda: _notifications_for_student(user_id)),
    }
    cache.set(cache_key, result, CACHE_TTL)
    return result


# --- Student helpers for recent messages/notifications/reviews ---

def _recent_messages_for_student(user_id: int) -> list[dict]:
    # Prefer real chat messages (latest from any conversation)
    conv_ids = list(
        Conversation.objects.filter(models.Q(student_id=user_id) | models.Q(tutor_id=user_id))
        .values_list("id", flat=True)
    )
    if conv_ids:
        msgs = (
            Message.objects.filter(conversation_id__in=conv_ids)
            .select_related("sender", "conversation__tutor", "conversation__student")
            .order_by("-created_at")[:6]
        )
        out = []
        for m in msgs:
            # For student view: actor is the other party (tutor if exists)
            conv = m.conversation
            other = conv.tutor if conv.student_id == user_id else conv.student
            out.append({
                "id": f"msg:{m.id}",
                "text": m.body,
                "createdAt": m.created_at,
                "actor": {"name": f"{other.first_name} {other.last_name}".strip()},
            })
        if out:
            return out

    # Fallback: Use recent AuditLog events as message-like entries
    actions = [
        "booking.create",
        "booking.confirm",
        "booking.cancel",
        "booking.reschedule",
        "lesson.start",
        "lesson.complete",
    ]
    logs = (
        AuditLog.objects.filter(user_id=user_id, action__in=actions)
        .order_by("-created_at")[:6]
    )
    items: list[dict] = []
    # Build map booking_id -> booking to avoid N+1
    ids = [l.entity_id for l in logs if l.entity == "booking" and l.entity_id]
    bmap = {str(b.id): b for b in Booking.objects.filter(id__in=ids).select_related("tutor")}
    for l in logs:
        b = bmap.get(l.entity_id)
        tutor = getattr(b, "tutor", None)
        tutor_name = f"{getattr(tutor, 'first_name', '')} {getattr(tutor, 'last_name', '')}".strip() if tutor else ""
        text = _humanize_student_event(l.action, tutor_name)
        items.append({
            "id": f"log:{l.id}",
            "text": text,
            "createdAt": l.created_at,
            "bookingId": l.entity_id or None,
            "actor": {"name": tutor_name or "System"},
        })
    return items


def _humanize_student_event(action: str, tutor_name: str) -> str:
    m = {
        "booking.create": f"{tutor_name or 'Siz'} dars bron qildingiz",
        "booking.confirm": f"{tutor_name or 'Tutor'} darsni tasdiqladi",
        "booking.cancel": f"Bron bekor qilindi",
        "booking.reschedule": f"Dars vaqti o'zgartirildi",
        "lesson.start": f"Dars boshlandi",
        "lesson.complete": f"Dars yakunlandi",
    }
    return m.get(action, action)


def _reviews_pending_for_student(user_id: int) -> dict:
    # Find completed bookings without a review yet
    qs = (
        Booking.objects.filter(student_id=user_id, status=Booking.Status.COMPLETED)
        .select_related("tutor")
        .order_by("-end_at")
    )
    items = []
    count = 0
    for b in qs:
        if not Review.objects.filter(booking=b).exists():
            count += 1
            if len(items) < 5:
                t = b.tutor
                items.append({
                    "bookingId": str(b.id),
                    "tutor": {"id": str(t.id), "fullName": f"{t.first_name} {t.last_name}".strip()},
                    "completedAtUTC": b.end_at,
                })
    return {"count": count, "items": items}


def _notifications_for_student(user_id: int) -> dict:
    recent_notifications = list(
        Notification.objects.filter(user_id=user_id)
        .order_by("-created_at")[:6]
    )
    if recent_notifications:
        unread = Notification.objects.filter(user_id=user_id, read_at__isnull=True).count()
        return {
            "unread": unread,
            "items": [
                {
                    "id": f"notif:{n.id}",
                    "channel": n.channel,
                    "title": n.payload.get("title") or n.type,
                    "createdAt": n.created_at,
                    "readAt": n.read_at,
                }
                for n in recent_notifications
            ],
        }

    User = get_user_model()
    phone = User.objects.filter(id=user_id).values_list("phone", flat=True).first()
    now = timezone.now()
    seven_days = now - timezone.timedelta(days=7)
    items: list[dict] = []
    # SMS notifications to this user's phone in last 7 days
    if phone:
        sms_qs = SmsLog.objects.filter(to_number=phone, created_at__gte=seven_days).order_by("-created_at")[:3]
        for s in sms_qs:
            items.append({
                "id": f"sms:{s.id}",
                "channel": "sms",
                "title": "SMS yuborildi",
                "createdAt": s.created_at,
            })
    # In-app style notifications sourced from recent audit logs
    log_qs = AuditLog.objects.filter(user_id=user_id, created_at__gte=seven_days).order_by("-created_at")[:5]
    for l in log_qs:
        items.append({
            "id": f"log:{l.id}",
            "channel": "in_app",
            "title": _humanize_student_event(l.action, ""),
            "createdAt": l.created_at,
        })
    # Sort by createdAt desc and cap to 6
    items.sort(key=lambda x: x["createdAt"], reverse=True)
    items = items[:6]
    unread = len(items)
    return {"unread": unread, "items": items}


def _notifications_for_tutor(user_id: int) -> dict:
    recent_notifications = list(
        Notification.objects.filter(user_id=user_id)
        .order_by("-created_at")[:6]
    )
    if recent_notifications:
        unread = Notification.objects.filter(user_id=user_id, read_at__isnull=True).count()
        return {
            "unread": unread,
            "items": [
                {
                    "id": f"notif:{n.id}",
                    "channel": n.channel,
                    "title": n.payload.get("title") or n.type,
                    "createdAt": n.created_at,
                    "readAt": n.read_at,
                }
                for n in recent_notifications
            ],
        }

    now = timezone.now()
    seven_days = now - timezone.timedelta(days=7)
    logs = (
        AuditLog.objects.filter(user_id=user_id, created_at__gte=seven_days)
        .order_by("-created_at")[:6]
    )
    items = [
        {
            "id": f"log:{l.id}",
            "channel": "in_app",
            "title": l.action,
            "createdAt": l.created_at,
        }
        for l in logs
    ]
    return {"unread": len(items), "items": items}


def get_tutor_dashboard(user_id: int, tz: str) -> dict:
    cache_key = f"tutor-dashboard:{user_id}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    # Tutor profile progress
    def profile_progress():
        tp = TutorProfile.objects.filter(user_id=user_id).first()
        if not tp:
            return {"completion": 0.0, "label": "Boshlanish"}

        # Components toward basic completeness
        checks = [
            bool(tp.first_name),
            bool(tp.last_name),
            bool(tp.headline and len(tp.headline) >= 1),
            bool(tp.bio and len(tp.bio) >= 20),  # relaxed threshold per onboarding comment
            bool(tp.experience_years),
            bool(tp.languages),
            # Monthly courses are the only teaching products now
            (GroupCourse.objects.filter(
                tutor=tp,
                status__in=[
                    GroupCourse.Status.PUBLISHED,
                    GroupCourse.Status.IN_PROGRESS,
                    GroupCourse.Status.FULL,
                ],
            ).exists() if HAS_COURSES else False),
        ]
        total = len(checks)
        got = sum(1 for x in checks if x)
        comp = round(got / total, 2) if total else 0.0
        if comp >= 0.75:
            label = "Tayyor"
        elif comp >= 0.5:
            label = "Onboarding"
        elif comp >= 0.25:
            label = "Profil"
        else:
            label = "Boshlanish"
        return {"completion": comp, "label": label}

    # Today lessons for tutor (TZ-bound window)
    def today_list():
        qs = Booking.today_for_tutor(user_id, tz, limit=8)
        items = []
        for b in qs:
            student = b.student
            items.append({
                "id": str(b.id),
                "startAtUTC": b.start_at,
                "endAtUTC": b.end_at,
                "durationMin": b.duration_min,
                "subject": b.subject_name,
                "student": {"id": str(student.id), "fullName": f"{student.first_name} {student.last_name}".strip(), "avatarUrl": getattr(getattr(student, 'student_profile', None), 'avatar_url', None) or getattr(student, 'avatar_url', None)},
                "status": b.status,
            })
        return items

    # Earnings summary (all-time) - now from SubscriptionPayment (group courses)
    def summary_cards():
        from django.db.models import Sum
        tp = TutorProfile.objects.filter(user_id=user_id).first()
        # Old booking Payment model removed; earnings now from SubscriptionPayment
        total = 0
        if HAS_COURSES:
            total = SubscriptionPayment.objects.filter(
                subscription__course__tutor__user_id=user_id,
                status=SubscriptionPayment.Status.PAID,
            ).aggregate(s=Sum("amount_uzs"))["s"] or 0
        total_lessons = Booking.objects.filter(tutor_id=user_id).count()
        taught_students = (
            Booking.objects.filter(tutor_id=user_id)
            .values("student_id")
            .distinct()
            .count()
        )
        avg_rating = float(getattr(tp, "rating", 0) or 0)
        return {
            "totalLessons": total_lessons,
            "taughtStudents": taught_students,
            "avgRating": avg_rating,
            "totalEarningsUzs": total,
        }

    # Booking requests awaiting tutor action
    def booking_requests():
        qs = (
            Booking.objects.filter(tutor_id=user_id, status=Booking.Status.REQUESTED)
            .select_related("student")
            .order_by("start_at")[:6]
        )
        items = []
        for b in qs:
            s = b.student
            items.append({
                "id": str(b.id),
                "startAtUTC": b.start_at,
                "durationMin": b.duration_min,
                "subject": b.subject_name,
                "student": {
                    "id": str(s.id),
                    "fullName": f"{s.first_name} {s.last_name}".strip(),
                    "avatarUrl": getattr(getattr(s, 'student_profile', None), 'avatar_url', None) or getattr(s, 'avatar_url', None),
                },
            })
        return items

    # This month stats (TZ window)
    def month_stats():
        from zoneinfo import ZoneInfo
        try:
            tzinfo = ZoneInfo(tz)
        except Exception:
            tzinfo = ZoneInfo("UTC")
        now_local = timezone.now().astimezone(tzinfo)
        start = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if start.month == 12:
            next_m = start.replace(year=start.year + 1, month=1)
        else:
            next_m = start.replace(month=start.month + 1)
        utc = ZoneInfo("UTC")
        start_utc = start.astimezone(utc)
        next_utc = next_m.astimezone(utc)
        from django.db.models import Sum
        # Old booking Payment model removed; monthly earnings now from SubscriptionPayment
        monthly = 0
        if HAS_COURSES:
            monthly = SubscriptionPayment.objects.filter(
                subscription__course__tutor__user_id=user_id,
                status=SubscriptionPayment.Status.PAID,
                paid_at__gte=start_utc,
                paid_at__lt=next_utc,
            ).aggregate(s=Sum("amount_uzs"))["s"] or 0
        # Completion rate = completed / (completed + canceled) for bookings starting this month
        b_qs = Booking.objects.filter(
            tutor_id=user_id,
            start_at__gte=start_utc,
            start_at__lt=next_utc,
        )
        completed = b_qs.filter(status=Booking.Status.COMPLETED).count()
        canceled = b_qs.filter(status=Booking.Status.CANCELED).count()
        denom = completed + canceled
        completion_rate = round((completed / denom), 2) if denom else 0.0

        # New students = students whose FIRST booking with this tutor falls in this month window
        # Efficient-ish two-pass approach
        import itertools
        firsts = (
            Booking.objects.filter(tutor_id=user_id)
            .values("student_id")
            .annotate(first_start=models.Min("start_at"))
        )
        new_students = sum(1 for row in firsts if start_utc <= row["first_start"] < next_utc)

        return {
            "completionRate": completion_rate,
            "responseTimeAvg": "0",  # TODO: compute from messaging once available
            "newStudents": new_students,
            "monthlyEarningsUzs": monthly,
        }

    # Group courses for tutor
    def group_courses():
        if not HAS_COURSES:
            return {"courses": [], "stats": {}}
        
        courses = GroupCourse.objects.filter(
            tutor__user_id=user_id,
            status__in=[
                GroupCourse.Status.PUBLISHED,
                GroupCourse.Status.IN_PROGRESS,
            ],
        ).prefetch_related("subscriptions")[:5]
        
        items = []
        total_students = 0
        for course in courses:
            active_count = course.active_students_count
            total_students += active_count
            
            # Next session
            next_session = CourseSession.objects.filter(
                course=course,
                status=CourseSession.Status.SCHEDULED,
                start_at__gte=timezone.now(),
            ).order_by("start_at").first()
            
            items.append({
                "id": str(course.id),
                "title": course.title,
                "status": course.status,
                "activeStudents": active_count,
                "maxStudents": course.max_students,
                "monthlyPrice": course.monthly_price_uzs,
                "nextSession": {
                    "id": str(next_session.id),
                    "startAt": next_session.start_at,
                    "sessionNumber": next_session.session_number,
                } if next_session else None,
            })
        
        return {
            "courses": items,
            "stats": {
                "totalCourses": len(items),
                "totalStudents": total_students,
            },
        }

    # Today's group sessions for tutor
    def today_group_sessions():
        if not HAS_COURSES:
            return []
        
        from zoneinfo import ZoneInfo
        try:
            tzinfo = ZoneInfo(tz)
        except Exception:
            tzinfo = ZoneInfo("UTC")
        
        now_local = timezone.now().astimezone(tzinfo)
        start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timezone.timedelta(days=1)
        utc = ZoneInfo("UTC")
        start_utc = start.astimezone(utc)
        end_utc = end.astimezone(utc)
        
        sessions = CourseSession.objects.filter(
            course__tutor__user_id=user_id,
            start_at__gte=start_utc,
            start_at__lt=end_utc,
        ).select_related("course").order_by("start_at")[:8]
        
        items = []
        for s in sessions:
            items.append({
                "sessionId": str(s.id),
                "courseTitle": s.course.title,
                "sessionNumber": s.session_number,
                "startAt": s.start_at,
                "endAt": s.end_at,
                "status": s.status,
                "roomUuid": s.room_uuid,
            })
        return items

    # Group courses earnings this month
    def group_earnings():
        if not HAS_COURSES:
            return {"monthlyEarnings": 0, "totalEarnings": 0}
        
        from zoneinfo import ZoneInfo
        try:
            tzinfo = ZoneInfo(tz)
        except Exception:
            tzinfo = ZoneInfo("UTC")
        
        now_local = timezone.now().astimezone(tzinfo)
        start = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if start.month == 12:
            next_m = start.replace(year=start.year + 1, month=1)
        else:
            next_m = start.replace(month=start.month + 1)
        utc = ZoneInfo("UTC")
        start_utc = start.astimezone(utc)
        next_utc = next_m.astimezone(utc)
        
        # Get tutor's course IDs
        course_ids = GroupCourse.objects.filter(
            tutor__user_id=user_id
        ).values_list("id", flat=True)
        
        # Monthly earnings
        monthly = SubscriptionPayment.objects.filter(
            subscription__course_id__in=course_ids,
            status=SubscriptionPayment.Status.PAID,
            paid_at__gte=start_utc,
            paid_at__lt=next_utc,
        ).aggregate(s=Sum("amount_uzs"))["s"] or 0
        
        # Total earnings
        total = SubscriptionPayment.objects.filter(
            subscription__course_id__in=course_ids,
            status=SubscriptionPayment.Status.PAID,
        ).aggregate(s=Sum("amount_uzs"))["s"] or 0
        
        return {
            "monthlyEarnings": monthly,
            "totalEarnings": total,
        }

    # Profile visibility status - whether tutor is visible in search
    def profile_visibility():
        tp = TutorProfile.objects.filter(user_id=user_id).first()
        if not tp:
            return {"visible": False, "reason": "no_profile"}
        
        if tp.status != "approved":
            return {"visible": False, "reason": "not_approved", "status": tp.status}
        
        # Check if tutor has at least one teaching product
        has_individual_course = False
        has_group_course = False
        if HAS_COURSES:
            courses_qs = GroupCourse.objects.filter(
                tutor=tp,
                status__in=[
                    GroupCourse.Status.PUBLISHED,
                    GroupCourse.Status.IN_PROGRESS,
                    GroupCourse.Status.FULL,
                ],
            )
            has_individual_course = courses_qs.filter(course_type=GroupCourse.CourseType.INDIVIDUAL).exists()
            has_group_course = courses_qs.filter(course_type=GroupCourse.CourseType.GROUP).exists()

        if not (has_individual_course or has_group_course):
            return {
                "visible": False,
                "reason": "no_teaching_product",
                "message": "O'quvchilar sizni topishi uchun kurs yarating",
                "actions": [
                    {"type": "add_course", "label": "Guruh kurs yaratish", "href": "/tutor/courses/new"},
                ],
            }
        
        return {
            "visible": True,
            "hasIndividualOffer": has_individual_course,
            "hasGroupCourse": has_group_course,
        }

    result = {
        "role": "tutor",
        "profileProgress": _soft(profile_progress),
        "profileVisibility": _soft(profile_visibility),  # NEW: visibility status
        "summaryCards": _soft(summary_cards),
        "todayLessons": _soft(today_list),
        "bookingRequests": _soft(booking_requests),
        "thisMonthStats": _soft(month_stats),
        "notifications": _soft(lambda: _notifications_for_tutor(user_id)),
        # Group courses
        "groupCourses": _soft(group_courses),
        "todayGroupSessions": _soft(today_group_sessions),
        "groupEarnings": _soft(group_earnings),
    }
    cache.set(cache_key, result, CACHE_TTL)
    return result
