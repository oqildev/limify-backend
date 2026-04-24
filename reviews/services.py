from __future__ import annotations

from datetime import timedelta
from typing import Optional
from uuid import UUID

from django.db import transaction
from django.db.utils import IntegrityError
from django.db.models import Avg, Count, F, IntegerField, OuterRef, Q, Subquery, Window
from django.db.models.functions import Coalesce, TruncMonth
from django.db.models.functions.window import Rank
from django.core.cache import cache
from django.utils import timezone
from django.utils.html import strip_tags
from rest_framework.exceptions import ValidationError

from courses.models import CourseSession, SessionParticipant
from reviews.models import Review, ReviewHelpful, ReviewReply
from notifications.services.in_app import create_in_app_notification


class ReviewNotFound(Exception):
    pass


class ReviewNotAllowed(Exception):
    pass


class ReviewReplyAlreadyExists(Exception):
    pass


class LessonNotFound(Exception):
    pass


class LessonNotParticipant(Exception):
    pass


class LessonNotCompleted(Exception):
    pass


# Backward-compatible aliases (the API/Problem codes still say BOOKING_*).
BookingNotFound = LessonNotFound
BookingNotParticipant = LessonNotParticipant
BookingNotCompleted = LessonNotCompleted


class ReviewAlreadyExists(Exception):
    pass


def update_review_by_student(
    *,
    student_id: int,
    review_public_id: UUID,
    rating: int | None = None,
    teaching_quality: int | None = None,
    communication_skills: int | None = None,
    punctuality: int | None = None,
    lesson_preparation: int | None = None,
    is_anonymous: bool | None = None,
    would_recommend: bool | None = None,
    comment: str | None = None,
) -> None:
    with transaction.atomic():
        review = (
            Review.objects.select_for_update()
            .select_related("reply")
            .filter(public_id=review_public_id, student_id=student_id)
            .first()
        )
        if not review:
            raise ReviewNotFound()

        # If tutor already replied, lock the review content.
        legacy_has_reply = bool((review.reply_text or "").strip())
        rel_has_reply = getattr(review, "reply", None) is not None
        if legacy_has_reply or rel_has_reply:
            raise ReviewNotAllowed()

        update_fields: list[str] = []

        if rating is not None:
            review.rating = rating
            update_fields.append("rating")
        if teaching_quality is not None:
            review.teaching_quality = teaching_quality
            update_fields.append("teaching_quality")
        if communication_skills is not None:
            review.communication_skills = communication_skills
            update_fields.append("communication_skills")
        if punctuality is not None:
            review.punctuality = punctuality
            update_fields.append("punctuality")
        if lesson_preparation is not None:
            review.lesson_preparation = lesson_preparation
            update_fields.append("lesson_preparation")
        if is_anonymous is not None:
            review.is_anonymous = bool(is_anonymous)
            update_fields.append("is_anonymous")
        if would_recommend is not None:
            review.would_recommend = bool(would_recommend)
            update_fields.append("would_recommend")
        if comment is not None:
            raw = (comment or "").strip()
            clean = strip_tags(raw).strip()
            if clean and len(clean) < 5:
                raise ValidationError({"comment": ["Ensure this field has at least 5 characters."]})
            review.comment = clean
            update_fields.append("comment")

        if update_fields:
            review.save(update_fields=update_fields)


def _clean_reply_text(value: str) -> str:
    txt = (value or "").strip()
    if len(txt) < 3:
        raise ValidationError({"reply": ["Ensure this field has at least 3 characters."]})
    if len(txt) > 1000:
        raise ValidationError({"reply": ["Ensure this field has no more than 1000 characters."]})
    return txt


def get_tutor_reviews_queryset(
    *,
    tutor_id: int,
    rating: Optional[int] = None,
    has_reply: Optional[bool] = None,
    ordering: str = "-created_at",
):
    # Helpful votes count (avoid N+1)
    helpful_cnt = (
        ReviewHelpful.objects.filter(review_id=OuterRef("pk"))
        .values("review_id")
        .annotate(c=Count("id"))
        .values("c")[:1]
    )

    # Total attended lessons between this tutor and the review's student
    lessons_cnt = (
        SessionParticipant.objects.filter(
            subscription__student_id=OuterRef("student_id"),
            status=SessionParticipant.Status.ATTENDED,
            session__status=CourseSession.Status.COMPLETED,
            session__course__tutor__user_id=tutor_id,
        )
        .values("subscription__student_id")
        .annotate(c=Count("id"))
        .values("c")[:1]
    )

    qs = (
        Review.objects.filter(tutor_id=tutor_id)
        .select_related(
            "booking",
            "session_participant",
            "session_participant__session",
            "session_participant__session__course",
            "session_participant__session__course__subject",
            "student",
            "student__student_profile",
        )
        .select_related("reply")
        .annotate(helpfulCount=Coalesce(Subquery(helpful_cnt, output_field=IntegerField()), 0))
        .annotate(totalLessonsWithTutor=Coalesce(Subquery(lessons_cnt, output_field=IntegerField()), 0))
    )

    if rating in {1, 2, 3, 4, 5}:
        qs = qs.filter(rating=rating)

    if has_reply is True:
        qs = qs.filter(reply__isnull=False)
    elif has_reply is False:
        qs = qs.filter(reply__isnull=True)

    if ordering not in {"created_at", "-created_at"}:
        ordering = "-created_at"
    return qs.order_by(ordering)


def get_tutor_ratings_summary(*, tutor_id: int) -> dict:
    agg = Review.objects.filter(tutor_id=tutor_id).aggregate(a=Avg("rating"), c=Count("id"))
    avg = float(agg.get("a") or 0)
    total = int(agg.get("c") or 0)

    qs = Review.objects.filter(tutor_id=tutor_id).values("rating").annotate(c=Count("id"))
    distribution = {str(i): 0 for i in range(1, 6)}
    for row in qs:
        distribution[str(row["rating"])] = int(row["c"])

    now = timezone.now()
    last30_agg = (
        Review.objects.filter(tutor_id=tutor_id, created_at__gte=now - timezone.timedelta(days=30))
        .aggregate(a=Avg("rating"))
    )
    last30 = float(last30_agg.get("a") or 0)

    # This month / last month deltas
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    prev_month_start = (month_start - timezone.timedelta(days=1)).replace(day=1)

    this_month = Review.objects.filter(tutor_id=tutor_id, created_at__gte=month_start)
    prev_month = Review.objects.filter(tutor_id=tutor_id, created_at__gte=prev_month_start, created_at__lt=month_start)

    this_month_agg = this_month.aggregate(a=Avg("rating"), c=Count("id"))
    prev_month_agg = prev_month.aggregate(a=Avg("rating"), c=Count("id"))

    this_month_avg = float(this_month_agg.get("a") or 0)
    prev_month_avg = float(prev_month_agg.get("a") or 0)
    this_month_total = int(this_month_agg.get("c") or 0)
    prev_month_total = int(prev_month_agg.get("c") or 0)

    # Tutor response rate: how many reviews have a reply (new relation OR legacy reply_text)
    replied_count = Review.objects.filter(tutor_id=tutor_id).filter(
        Q(reply__isnull=False) | ~Q(reply_text="")
    ).count()
    response_rate = round((replied_count / total) * 100, 1) if total else 0.0

    # Platform average rating (cached)
    platform_avg_cache_key = "ratings:platform_avg"
    platform_avg_cached = cache.get(platform_avg_cache_key)
    if platform_avg_cached is None:
        platform_avg_cached = float(Review.objects.aggregate(a=Avg("rating")).get("a") or 0)
        cache.set(platform_avg_cache_key, platform_avg_cached, timeout=300)
    platform_avg = float(platform_avg_cached or 0)

    above_platform_percent = 0.0
    if platform_avg > 0 and total:
        above_platform_percent = round(((avg - platform_avg) / platform_avg) * 100, 1)

    # Rating trends (last 6 months, inclusive)
    def _sub_months(dt, months: int):
        y, m = dt.year, dt.month
        m2 = m - months
        while m2 <= 0:
            m2 += 12
            y -= 1
        return dt.replace(year=y, month=m2, day=1)

    earliest_month = _sub_months(month_start, 5)
    trend_rows = (
        Review.objects.filter(tutor_id=tutor_id, created_at__gte=earliest_month)
        .annotate(m=TruncMonth("created_at"))
        .values("m")
        .annotate(a=Avg("rating"), c=Count("id"))
        .order_by("m")
    )
    trend_map = {row["m"].date().isoformat(): row for row in trend_rows if row.get("m")}
    trends = []
    cur = earliest_month
    for _ in range(6):
        key = cur.date().isoformat()
        row = trend_map.get(key)
        trends.append(
            {
                "month": key,  # YYYY-MM-01
                "averageRating": round(float(row.get("a") or 0), 1) if row and row.get("a") else 0,
                "totalReviews": int(row.get("c") or 0) if row else 0,
            }
        )
        # advance by 1 month
        if cur.month == 12:
            cur = cur.replace(year=cur.year + 1, month=1, day=1)
        else:
            cur = cur.replace(month=cur.month + 1, day=1)

    # Subject ("course") performance for this tutor
    subj_rows = (
        Review.objects.filter(tutor_id=tutor_id)
        .values(
            subject_slug=Coalesce(
                "session_participant__session__course__subject__slug",
                "booking__subject_slug",
            ),
            subject_name=Coalesce(
                "session_participant__session__course__subject__name",
                "booking__subject_name",
            ),
        )
        .annotate(a=Avg("rating"), c=Count("id"))
        .order_by("-c", "subject_name")
    )
    subjects = []
    for row in subj_rows:
        subjects.append(
            {
                "subjectSlug": row.get("subject_slug") or None,
                "subject": row.get("subject_name") or (row.get("subject_slug") or ""),
                "averageRating": round(float(row.get("a") or 0), 1) if row.get("a") else 0,
                "totalReviews": int(row.get("c") or 0),
            }
        )

    # Rank within the tutor's top subject (by review count)
    top_subject = subjects[0] if subjects else None
    top_subject_rank = None
    if top_subject and top_subject.get("subjectSlug"):
        slug = top_subject["subjectSlug"]
        # distinct tutor count for percentile
        total_tutors = (
            Review.objects.filter(
                Q(session_participant__session__course__subject__slug=slug)
                | Q(booking__subject_slug=slug)
            )
            .values("tutor_id")
            .distinct()
            .count()
        )
        ranked = (
            Review.objects.filter(
                Q(session_participant__session__course__subject__slug=slug)
                | Q(booking__subject_slug=slug)
            )
            .values("tutor_id")
            .annotate(avg=Avg("rating"), cnt=Count("id"))
            .annotate(
                rank=Window(
                    expression=Rank(),
                    order_by=[F("avg").desc(), F("cnt").desc(), F("tutor_id").asc()],
                )
            )
            .filter(tutor_id=tutor_id)
            .values("rank")
            .order_by("rank")
            .first()
        )

        rank = int(ranked.get("rank")) if ranked and ranked.get("rank") else None
        if rank is not None and total_tutors:
            percentile = int(round((1 - ((rank - 1) / total_tutors)) * 100))
            top_subject_rank = {
                "subjectSlug": slug,
                "subject": top_subject.get("subject"),
                "rank": rank,
                "totalTutors": total_tutors,
                "percentile": percentile,
            }

    return {
        # existing fields (keep stable for frontend)
        "averageRating": round(avg, 1) if total else 0,
        "totalReviews": total,
        "last30DaysAverage": round(last30, 1) if last30_agg.get("a") else 0,
        "distribution": distribution,
        # dashboard extras
        "thisMonth": {
            "averageRating": round(this_month_avg, 1) if this_month_total else 0,
            "totalReviews": this_month_total,
            "deltaAverageRating": round(this_month_avg - prev_month_avg, 1) if (this_month_total and prev_month_total) else 0,
            "deltaTotalReviews": this_month_total - prev_month_total,
        },
        "platform": {
            "averageRating": round(platform_avg, 1) if platform_avg else 0,
            "abovePlatformPercent": above_platform_percent,
        },
        "responseRate": response_rate,
        "trends": trends,
        "subjects": subjects,
        "topSubjectRank": top_subject_rank,
    }


def create_review_reply(*, tutor_id: int, review_public_id: UUID, reply: str) -> None:
    reply_text = _clean_reply_text(reply)

    with transaction.atomic():
        review = (
            Review.objects.select_for_update()
            .filter(public_id=review_public_id)
            .first()
        )
        if not review:
            raise ReviewNotFound()
        if review.tutor_id != tutor_id:
            raise ReviewNotAllowed()

        legacy_has_reply = bool((review.reply_text or "").strip())
        rel_has_reply = ReviewReply.objects.filter(review_id=review.id).exists()
        if legacy_has_reply or rel_has_reply:
            raise ReviewReplyAlreadyExists()

        try:
            ReviewReply.objects.create(review=review, tutor_id=tutor_id, reply=reply_text)
        except IntegrityError:
            raise ReviewReplyAlreadyExists()

        # Keep legacy fields in sync for older/public endpoints.
        now = timezone.now()
        review.reply_text = reply_text
        review.reply_at = now
        review.save(update_fields=["reply_text", "reply_at"])

        create_in_app_notification(
            user_id=review.student_id,
            notif_type="review.reply.created",
            title_key="NOTIF_REVIEW_REPLY_CREATED_TITLE",
            body_key="NOTIF_REVIEW_REPLY_CREATED_BODY",
            payload={
                "title": "Sharhingizga javob yozildi",
                "reviewId": str(review.public_id),
                "tutorId": tutor_id,
            },
        )


def get_student_reviews_queryset(
    *,
    student_id: int,
    q: str | None = None,
    rating: int | None = None,
    ordering: str = "-created_at",
):
    qs = (
        Review.objects.filter(student_id=student_id)
        .annotate(helpfulCount=Count("helpful_votes", distinct=True))
        .select_related(
            "booking",
            "session_participant",
            "session_participant__session",
            "session_participant__session__course",
            "session_participant__session__course__subject",
            "tutor",
            "tutor__tutor_profile",
        )
        .select_related("reply")
    )

    if rating is not None:
        qs = qs.filter(rating=rating)

    if q:
        term = q.strip()
        if term:
            qs = qs.filter(
                Q(tutor__first_name__icontains=term)
                | Q(tutor__last_name__icontains=term)
                | Q(tutor__tutor_profile__first_name__icontains=term)
                | Q(tutor__tutor_profile__last_name__icontains=term)
                | Q(session_participant__session__course__subject__name__icontains=term)
                | Q(session_participant__session__course__subject__slug__icontains=term)
                | Q(booking__subject_name__icontains=term)
                | Q(booking__subject_slug__icontains=term)
            )

    safe_ordering = ordering if ordering in {"created_at", "-created_at"} else "-created_at"
    return qs.order_by(safe_ordering)


def get_student_reviews_summary(*, student_id: int) -> dict:
    now = timezone.now()

    base = Review.objects.filter(student_id=student_id)
    total = base.count()
    month_total = base.filter(created_at__year=now.year, created_at__month=now.month).count()
    avg = base.aggregate(a=Avg("rating")).get("a")
    pending = get_student_pending_sessions_queryset(student_id=student_id).count()
    helpful_received = ReviewHelpful.objects.filter(review__student_id=student_id).count()

    return {
        "reviewsWritten": total,
        "reviewsWrittenThisMonth": month_total,
        "averageRatingGiven": (round(float(avg), 1) if avg is not None else None),
        "pendingReviews": pending,
        "helpfulVotesReceived": helpful_received,
    }


def get_student_rating_distribution(*, student_id: int) -> list[dict[str, int]]:
    rows = (
        Review.objects.filter(student_id=student_id)
        .values("rating")
        .annotate(c=Count("id"))
        .order_by("-rating")
    )
    counts = {int(r["rating"]): int(r["c"]) for r in rows}
    return [{"rating": r, "count": counts.get(r, 0)} for r in range(5, 0, -1)]


def _consecutive_day_streak(dates_desc: list) -> tuple[int, int]:
    """Return (current_streak, best_streak) based on unique review dates (desc order)."""
    if not dates_desc:
        return 0, 0

    # Best streak
    best = 1
    run = 1
    for prev, cur in zip(dates_desc, dates_desc[1:]):
        if (prev - cur).days == 1:
            run += 1
            best = max(best, run)
        else:
            run = 1

    # Current streak from the most recent review date backwards
    current = 0
    expected = dates_desc[0]
    for d in dates_desc:
        if d == expected:
            current += 1
            expected = expected - timedelta(days=1)
        elif d < expected:
            break
    return current, best


def get_student_review_achievements(*, student_id: int) -> dict:
    total = Review.objects.filter(student_id=student_id).count()
    # Distinct dates, newest first
    dates = list(Review.objects.filter(student_id=student_id).dates("created_at", "day", order="DESC"))
    current_streak, best_streak = _consecutive_day_streak(dates)

    helpful_received = ReviewHelpful.objects.filter(review__student_id=student_id).count()
    # Heuristic: helpful votes per review scaled to 0..100.
    credibility = 0
    if total > 0:
        credibility = min(100, int(round((helpful_received / max(1, total)) * 10)))

    return {
        "topReviewer": {"earned": total >= 18, "threshold": 18, "count": total},
        "reviewStreak": {"current": current_streak, "best": best_streak, "unit": "days"},
        "helpfulReviewer": {
            "credibilityScore": credibility,
            "helpfulVotesReceived": helpful_received,
        },
    }


def get_student_pending_review_teachers(*, student_id: int) -> list[dict]:
    qs = get_student_pending_sessions_queryset(student_id=student_id)
    # Distinct by tutor user id
    seen: set[int] = set()
    out: list[dict] = []
    for sp in qs:
        session = getattr(sp, "session", None)
        course = getattr(session, "course", None) if session else None
        tutor_profile = getattr(course, "tutor", None) if course else None
        tutor_user = getattr(tutor_profile, "user", None) if tutor_profile else None
        tutor_user_id = getattr(tutor_user, "id", None) if tutor_user else None
        if tutor_user_id is None or tutor_user_id in seen:
            continue
        seen.add(tutor_user_id)
        subj = getattr(getattr(course, "subject", None), "name", "") if course else ""
        out.append(
            {
                "tutorId": tutor_user_id,
                "tutorName": (f"{getattr(tutor_profile, 'first_name', '')} {getattr(tutor_profile, 'last_name', '')}".strip() if tutor_profile else ""),
                "tutorAvatar": getattr(tutor_profile, "avatar_url", None) if tutor_profile else None,
                "subject": subj,
            }
        )
    return out


def get_student_pending_bookings_queryset(*, student_id: int):
    return get_student_pending_sessions_queryset(student_id=student_id)


def get_student_pending_sessions_queryset(*, student_id: int):
    return (
        SessionParticipant.objects.filter(
            subscription__student_id=student_id,
            status=SessionParticipant.Status.ATTENDED,
            session__status=CourseSession.Status.COMPLETED,
            review__isnull=True,
        )
        .select_related(
            "subscription",
            "subscription__student",
            "session",
            "session__course",
            "session__course__subject",
            "session__course__tutor",
            "session__course__tutor__user",
        )
        .order_by("-session__end_at")
    )


def submit_review_by_student(
    *,
    student_id: int,
    lesson_id: UUID | None = None,
    booking_id: UUID | None = None,
    rating: int,
    teaching_quality: int | None = None,
    communication_skills: int | None = None,
    punctuality: int | None = None,
    lesson_preparation: int | None = None,
    is_anonymous: bool = False,
    would_recommend: bool = True,
    comment: str | None,
) -> None:
    # Normalize & sanitize comment
    raw = (comment or "").strip()
    clean = strip_tags(raw).strip()
    if clean and len(clean) < 5:
        raise ValidationError({"comment": ["Ensure this field has at least 5 characters."]})

    effective_lesson_id = lesson_id or booking_id
    if effective_lesson_id is None:
        raise LessonNotFound()

    with transaction.atomic():
        session = (
            CourseSession.objects.select_related("course", "course__tutor", "course__tutor__user")
            .filter(id=effective_lesson_id)
            .first()
        )
        if not session:
            raise LessonNotFound()

        sp = (
            SessionParticipant.objects.select_for_update()
            .select_related("subscription")
            .filter(session_id=session.id, subscription__student_id=student_id)
            .first()
        )
        if not sp:
            raise LessonNotParticipant()

        # Must be an attended, completed session
        if session.status != CourseSession.Status.COMPLETED or sp.status != SessionParticipant.Status.ATTENDED:
            raise LessonNotCompleted()

        if Review.objects.filter(session_participant_id=sp.id).exists():
            raise ReviewAlreadyExists()

        tutor_user_id = session.course.tutor.user_id

        try:
            review = Review.objects.create(
                session_participant=sp,
                tutor_id=tutor_user_id,
                student_id=student_id,
                rating=rating,
                teaching_quality=teaching_quality,
                communication_skills=communication_skills,
                punctuality=punctuality,
                lesson_preparation=lesson_preparation,
                is_anonymous=bool(is_anonymous),
                would_recommend=bool(would_recommend),
                comment=clean,
            )
            create_in_app_notification(
                user_id=tutor_user_id,
                notif_type="review.created",
                title_key="NOTIF_REVIEW_CREATED_TITLE",
                body_key="NOTIF_REVIEW_CREATED_BODY",
                payload={
                    "title": "Sizga yangi sharh qoldirildi",
                    "reviewId": str(review.public_id),
                    "studentId": student_id,
                    "rating": rating,
                },
            )
        except IntegrityError:
            raise ReviewAlreadyExists()
