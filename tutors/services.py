from __future__ import annotations
from dataclasses import dataclass
from .models import TutorProfile, TutorQualification, TutorVideoIntro
import re
from django.db import models
from django.db.models import Q, Min
from typing import Any
import base64, json
from datetime import date, timedelta
from .availability import generate_slots
from .presence import get_many_online
from zoneinfo import ZoneInfo


def emit_profile_updated(tutor_id: int, reason: str, payload: dict | None = None):
    # TODO: push to queue (Redis/Celery) for search indexing
    return True


@dataclass
class CompletenessBreakdown:
    basic: int = 0
    bio: int = 0
    video: int = 0
    subjects: int = 0
    pricing: int = 0
    docs: int = 0

    def percent(self) -> int:
        return self.basic + self.bio + self.video + self.subjects + self.pricing + self.docs


def compute_completeness(tp: TutorProfile) -> dict:
    b = CompletenessBreakdown()
    # Basic: first/last, avatar, headline
    if tp.first_name and tp.last_name and tp.headline and tp.avatar_url:
        b.basic = 30
    # Bio >= 200
    if tp.bio and len(tp.bio) >= 200:
        b.bio = 15
    # Video ready
    if getattr(tp, "video_intro", None) and tp.video_intro.status == "ready":
        b.video = 10
    # Courses >= 1 (monthly products)
    try:
        from courses.models import GroupCourse
        course_qs = tp.group_courses.filter(
            status__in=[
                GroupCourse.Status.PUBLISHED,
                GroupCourse.Status.IN_PROGRESS,
                GroupCourse.Status.FULL,
            ]
        )
        if course_qs.exists():
            b.subjects = 20
            b.pricing = 15
    except Exception:
        pass
    # Docs >= 1
    if tp.qual_docs.exists():
        b.docs = 10
    return {
        "percent": b.percent(),
        "breakdown": {
            "basic": b.basic,
            "bio": b.bio,
            "video": b.video,
            "subjects": b.subjects,
            "pricing": b.pricing,
            "docs": b.docs,
        },
    }


_URL_EMAIL_PHONE_RE = re.compile(r"(https?://\S+|www\.\S+|\S+@\S+|\+?\d[\d\s\-()]{6,})", re.IGNORECASE)


def sanitize_text(text: str) -> str:
    if not text:
        return text
    # strip urls, emails, phones
    text = _URL_EMAIL_PHONE_RE.sub("[redacted]", text)
    return text


def contains_profanity(text: str) -> bool:
    # TODO: integrate a real profanity list or service; naive placeholder
    if not text:
        return False
    bad = {"fuck", "shit"}
    lowered = text.lower()
    return any(b in lowered for b in bad)


def _encode_cursor(last_id: int | None) -> dict:
    if not last_id:
        return {"next": None, "hasMore": False}
    raw = base64.b64encode(json.dumps({"id": last_id}).encode("utf-8")).decode("utf-8").rstrip("=")
    return {"next": raw, "hasMore": True}


def search_tutors(params: dict[str, Any]):
    """Return (items, next_cursor_dict, facets) according to search spec.
    Simplified relevance: if q provided order by -rating then id else rating sort chosen.
    
    Only shows tutors who are:
    1. Approved status
    2. Have at least one published course (individual or group)
    """
    # Base filter: approved tutors only
    qs = TutorProfile.objects.filter(status="approved")
    
    from courses.models import GroupCourse

    # Must have at least one published/in-progress course
    course_statuses = [
        GroupCourse.Status.PUBLISHED,
        GroupCourse.Status.IN_PROGRESS,
        GroupCourse.Status.FULL,
    ]
    has_course = GroupCourse.objects.filter(
        tutor_id=models.OuterRef("pk"),
        status__in=course_statuses,
    )
    qs = qs.annotate(has_course=models.Exists(has_course)).filter(has_course=True)

    qs = qs.prefetch_related("group_courses", "video_intro")
    q = params.get("q")
    subject = params.get("subject")
    level = params.get("level")
    lang = params.get("lang")
    price_min = params.get("priceMin")
    price_max = params.get("priceMax")
    rating_min = params.get("ratingMin")
    available_at = params.get("availableAt")
    cursor_token = params.get("cursor")
    limit = params.get("limit") or 20

    # Text search naive
    if q:
        q_ilike = Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(headline__icontains=q) | Q(bio__icontains=q)
        qs = qs.filter(q_ilike)
    if lang:
        qs = qs.filter(languages__contains=[lang])
    if subject or price_min is not None or price_max is not None or level:
        # NOTE: priceMin/priceMax now represent monthly course price in UZS.
        sub_q = GroupCourse.objects.filter(
            tutor_id__in=qs.values_list("pk", flat=True),
            status__in=course_statuses,
        )
        if subject:
            sub_q = sub_q.filter(subject__slug=subject)
        if price_min is not None:
            sub_q = sub_q.filter(monthly_price_uzs__gte=price_min)
        if price_max is not None:
            sub_q = sub_q.filter(monthly_price_uzs__lte=price_max)
        if level:
            sub_q = sub_q.filter(levels__contains=[level])
        tutor_ids = list(sub_q.values_list("tutor_id", flat=True).distinct())
        qs = qs.filter(pk__in=tutor_ids)
    if rating_min is not None:
        qs = qs.filter(rating__gte=rating_min)

    # Cursor
    if cursor_token:
        try:
            data = json.loads(base64.b64decode(cursor_token + "==").decode("utf-8"))
            last_id = data.get("id")
            if last_id:
                qs = qs.filter(user_id__gt=last_id)
        except Exception:
            pass

    sort = params.get("sort") or "relevance"
    if sort == "rating":
        qs = qs.order_by("-rating", "user_id")
    elif sort == "price_low":
        qs = qs.annotate(
            min_price=Min(
                "group_courses__monthly_price_uzs",
                filter=Q(group_courses__status__in=course_statuses),
            )
        ).order_by("min_price", "user_id")
    elif sort == "price_high":
        qs = qs.annotate(
            min_price=Min(
                "group_courses__monthly_price_uzs",
                filter=Q(group_courses__status__in=course_statuses),
            )
        ).order_by("-min_price", "user_id")
    else:
        # relevance fallback: rating desc then reviews_count desc then id
        qs = qs.order_by("-rating", "-reviews_count", "user_id")

    items = list(qs[: limit + 1])
    has_more = len(items) > limit
    if has_more:
        last = items[limit - 1]
        next_cursor = _encode_cursor(last.user_id)
        items = items[:limit]
    else:
        next_cursor = {"next": None, "hasMore": False}

    # Availability summary (best-effort) for today/next slot
    from django.utils import timezone
    today = timezone.now().date()
    avail_cache = {}
    for tp in items:
        try:
            slots_today = generate_slots(tp, today, today + timedelta(days=1), return_local=False)
            has_today = bool(slots_today)
            # next 7 days
            slots_week = generate_slots(tp, today, today + timedelta(days=7), return_local=False)
            first_slot = slots_week[0]["start"] if slots_week else None
            avail_cache[tp.user_id] = {"today": has_today, "nextSlotUtc": first_slot}
        except Exception:
            avail_cache[tp.user_id] = {"today": False, "nextSlotUtc": None}

    # Resolve presence for the page of tutors (used for items and facets)
    pres_map = get_many_online([tp.user_id for tp in items]) if items else {}

    # Facets (basic counts without heavy recalculation)
    # Monthly price ranges (UZS)
    price_ranges = [
        {
            "key": "50000-200000",
            "count": qs.filter(group_courses__monthly_price_uzs__gte=50_000, group_courses__monthly_price_uzs__lte=200_000, group_courses__status__in=course_statuses).distinct().count(),
        },
        {
            "key": "200000-500000",
            "count": qs.filter(group_courses__monthly_price_uzs__gte=200_000, group_courses__monthly_price_uzs__lte=500_000, group_courses__status__in=course_statuses).distinct().count(),
        },
        {
            "key": "500000+",
            "count": qs.filter(group_courses__monthly_price_uzs__gte=500_000, group_courses__status__in=course_statuses).distinct().count(),
        },
    ]
    ratings_facet = [
        {"key": "3_plus", "count": qs.filter(rating__gte=3).count()},
        {"key": "4_plus", "count": qs.filter(rating__gte=4).count()},
        {"key": "5", "count": qs.filter(rating__gte=5).count()},
    ]
    availability_facet = [
        {"key": "today", "count": sum(1 for tp in items if avail_cache.get(tp.user_id, {}).get("today"))},
        {"key": "this_week", "count": sum(1 for tp in items if avail_cache.get(tp.user_id, {}).get("nextSlotUtc"))},
        {"key": "online_now", "count": sum(1 for tp in items if pres_map.get(tp.user_id))},
    ]
    facets = {"priceRanges": price_ranges, "ratings": ratings_facet, "availability": availability_facet}

    # Build serialized-like dict items (serializer will finalize)
    out_items = []
    for tp in items:
        courses_qs = tp.group_courses.filter(status__in=course_statuses).select_related("subject")
        has_individual_course = courses_qs.filter(course_type=GroupCourse.CourseType.INDIVIDUAL).exists()
        has_group_course = courses_qs.filter(course_type=GroupCourse.CourseType.GROUP).exists()
        subjects = list(courses_qs.values_list("subject__slug", flat=True).distinct())
        min_price_course = courses_qs.order_by("monthly_price_uzs").first()
        monthly_price = min_price_course.monthly_price_uzs if min_price_course else None
        levels = sorted({lv for c in courses_qs for lv in (c.levels or [])})
        video = getattr(tp, "video_intro", None)
        badges = []
        if tp.kyc_status == "verified":
            badges.append("verified")
        if (timezone.now() - tp.created_at).days <= 14:
            badges.append("new")
        is_verified = tp.kyc_status == "verified"
        avail = avail_cache.get(tp.user_id, {"today": False, "nextSlotUtc": None})
        out_items.append({
            "user_id": tp.user_id,
            "first_name": tp.first_name,
            "last_name": tp.last_name,
            "hasIndividualOffer": has_individual_course,
            "hasGroupCourse": has_group_course,
            "subjects": subjects,
            "headline": tp.headline,
            "bio": tp.bio or "",  # description field source
            "monthly_price_uzs": monthly_price,
            "rating": tp.rating,
            "reviews_count": tp.reviews_count,
            "students_count": tp.students_count,
            "lessons_count": tp.lessons_count,
            "languages": tp.languages,
            "levels": levels,
            "isVerified": is_verified,
            "isOnline": bool(pres_map.get(tp.user_id, False)),
            "availabilitySummary": avail,
            "badges": badges,
            "media": {"avatarUrl": tp.avatar_url or None, "introVideoUrl": (video.url if video and video.status == "ready" else None)},
        })

    return out_items, next_cursor, facets
