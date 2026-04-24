"""Business logic for catalog/subjects API."""

from __future__ import annotations

from django.db.models import Avg, Count, Max, Min, Q
from catalog.models import Subject

def _published_course_statuses():
    from courses.models import GroupCourse
    return [
        GroupCourse.Status.PUBLISHED,
        GroupCourse.Status.IN_PROGRESS,
        GroupCourse.Status.FULL,
    ]


def get_subject_stats(subject_slug: str) -> dict:
    """
    Calculate statistics for a subject:
    - tutors_count: number of approved tutors with active offers for this subject
    - price_min, price_max: price range from active offers
    - average_rating: average rating of tutors teaching this subject
    - levels: list of levels available for this subject
    """
    from tutors.models import TutorProfile
    from courses.models import GroupCourse
    statuses = _published_course_statuses()
    
    # Approved tutors with published courses for this subject
    tutors_qs = TutorProfile.objects.filter(
        status="approved",
        group_courses__subject__slug=subject_slug,
        group_courses__status__in=statuses,
    ).distinct()
    
    tutors_count = tutors_qs.count()
    
    # Price range from published courses (monthly)
    price_stats = GroupCourse.objects.filter(
        subject__slug=subject_slug,
        status__in=statuses,
        tutor__status="approved",
    ).aggregate(
        min_price=Min("monthly_price_uzs"),
        max_price=Max("monthly_price_uzs"),
    )
    
    price_min = price_stats.get("min_price")
    price_max = price_stats.get("max_price")
    
    # Average rating
    # Prefer real reviews average for this subject (if reviews exist), otherwise fall back
    # to denormalized TutorProfile.rating.
    rating_avg_result = tutors_qs.aggregate(avg_rating=Avg("rating"))
    rating_avg = rating_avg_result.get("avg_rating") or 0.0

    review_avg = None
    review_count = 0
    try:
        from reviews.models import Review  # lazy import
        agg = Review.objects.filter(booking__subject_slug=subject_slug).aggregate(a=Avg("rating"), c=Count("id"))
        review_count = int(agg.get("c") or 0)
        review_avg = agg.get("a")
    except Exception:
        review_avg = None
        review_count = 0

    if review_count > 0 and review_avg is not None:
        rating_avg = float(review_avg)
    
    # Levels available for this subject (from courses)
    levels_set = set()
    courses = GroupCourse.objects.filter(
        subject__slug=subject_slug,
        status__in=statuses,
        tutor__status="approved",
    ).values_list("levels", flat=True)
    
    for level_list in courses:
        if level_list:
            levels_set.update(level_list)
    
    levels = sorted(list(levels_set))
    
    return {
        "tutorsCount": tutors_count,
        "priceMin": price_min,
        "priceMax": price_max,
        "averageRating": round(float(rating_avg), 2) if rating_avg else 0.0,
        "levels": levels,
    }


def get_subjects_stats_bulk(subject_slugs: list[str]) -> dict[str, dict]:
    """
    Bulk stats for many subjects (by slug), used by the Subjects page listing.

    Returns mapping: {slug: {tutorsCount, priceMin, priceMax, averageRating, levels}}
    """
    if not subject_slugs:
        return {}

    from courses.models import GroupCourse
    statuses = _published_course_statuses()

    courses = GroupCourse.objects.filter(
        subject__slug__in=subject_slugs,
        status__in=statuses,
        tutor__status="approved",
    )

    rows = courses.values("subject__slug").annotate(
        tutors_count=Count("tutor_id", distinct=True),
        price_min=Min("monthly_price_uzs"),
        price_max=Max("monthly_price_uzs"),
        avg_rating=Avg("tutor__rating"),
    )

    out: dict[str, dict] = {}
    for r in rows:
        avg = r.get("avg_rating")
        out[r["subject__slug"]] = {
            "tutorsCount": int(r.get("tutors_count") or 0),
            "priceMin": r.get("price_min"),
            "priceMax": r.get("price_max"),
            "averageRating": round(float(avg), 2) if avg else 0.0,
            "levels": [],
        }

    # If we have reviews for a subject, prefer their average as it's the source of truth.
    # Falls back to denormalized TutorProfile.rating when no reviews exist.
    try:
        from reviews.models import Review  # lazy import
        rev_rows = (
            Review.objects.filter(booking__subject_slug__in=list(out.keys()))
            .values("booking__subject_slug")
            .annotate(avg=Avg("rating"), c=Count("id"))
        )
        for rr in rev_rows:
            slug = rr.get("booking__subject_slug")
            if not slug or slug not in out:
                continue
            c = int(rr.get("c") or 0)
            a = rr.get("avg")
            if c > 0 and a is not None:
                out[slug]["averageRating"] = round(float(a), 2)
    except Exception:
        pass

    # Merge levels in Python to avoid Postgres ArrayAgg dimensionality errors.
    # (Legacy/corrupt rows may contain nested arrays.)
    levels_map: dict[str, set[str]] = {slug: set() for slug in out.keys()}

    def _add_levels(slug: str, value) -> None:
        if slug not in levels_map:
            return
        if value is None:
            return
        # Common expected shape: list[str]
        if isinstance(value, list):
            for item in value:
                if item is None:
                    continue
                if isinstance(item, list):
                    for sub in item:
                        if isinstance(sub, str) and sub:
                            levels_map[slug].add(sub)
                elif isinstance(item, str) and item:
                    levels_map[slug].add(item)
            return
        # Unexpected but seen in some datasets: a single string
        if isinstance(value, str) and value:
            levels_map[slug].add(value)

    for slug, levels in courses.values_list("subject__slug", "levels"):
        _add_levels(slug, levels)

    for slug, s in levels_map.items():
        if slug in out:
            out[slug]["levels"] = sorted(s)

    # Ensure all subjects exist in map (with defaults)
    for slug in subject_slugs:
        out.setdefault(
            slug,
            {
                "tutorsCount": 0,
                "priceMin": None,
                "priceMax": None,
                "averageRating": 0.0,
                "levels": [],
            },
        )

    return out


def search_subjects(params: dict) -> tuple[list[Subject], dict, dict, dict[str, dict]]:
    """
    Search and filter subjects with pagination.
    
    Returns:
        (items, pagination_meta)
    """
    from django.core.paginator import Paginator

    qs = Subject.objects.all()
    
    # Search by name or description
    search = params.get("q")
    if search:
        qs = qs.filter(
            Q(name__icontains=search) | Q(description__icontains=search)
        )
    
    # Filter by category
    category = params.get("category")
    if category:
        qs = qs.filter(category=category)
    
    # Filter by level (subjects that have tutors teaching at this level)
    level = params.get("level")
    if level:
        from courses.models import GroupCourse
        statuses = _published_course_statuses()
        # Find subjects where at least one approved tutor has a published course for this level
        subject_slugs = (
            GroupCourse.objects.filter(
                levels__contains=[level],
                status__in=statuses,
                tutor__status="approved",
            )
            .values_list("subject__slug", flat=True)
            .distinct()
        )
        qs = qs.filter(slug__in=subject_slugs)

    # Evaluate subjects, compute stats in bulk, then apply rating filter & sort.
    subjects = list(qs)
    stats_by_slug = get_subjects_stats_bulk([s.slug for s in subjects])

    # Filter by minimum rating (subject average rating >= ratingMin)
    min_rating = params.get("ratingMin")
    if min_rating is not None:
        min_rating_f = float(min_rating)
        subjects = [
            s for s in subjects
            if float(stats_by_slug.get(s.slug, {}).get("averageRating") or 0.0) >= min_rating_f
        ]

    # Sort
    sort = params.get("sort", "popularity")

    def none_last(val, *, reverse: bool = False):
        # For price sorts: keep None at the end.
        if val is None:
            return (1, 0)
        return (0, -val) if reverse else (0, val)

    if sort == "name":
        subjects.sort(key=lambda s: (s.name or "").lower())
    elif sort == "rating":
        subjects.sort(
            key=lambda s: (
                int(s.is_featured),
                int(s.is_trending),
                float(stats_by_slug[s.slug]["averageRating"]),
                int(stats_by_slug[s.slug]["tutorsCount"]),
                (s.name or "").lower(),
            ),
            reverse=True,
        )
    elif sort == "price_low":
        subjects.sort(
            key=lambda s: (
                -int(s.is_featured),
                -int(s.is_trending),
                none_last(stats_by_slug[s.slug]["priceMin"]),
                (s.name or "").lower(),
            )
        )
    elif sort == "price_high":
        subjects.sort(
            key=lambda s: (
                -int(s.is_featured),
                -int(s.is_trending),
                none_last(stats_by_slug[s.slug]["priceMax"], reverse=True),
                (s.name or "").lower(),
            )
        )
    else:  # popularity
        subjects.sort(
            key=lambda s: (
                int(s.is_featured),
                int(s.is_trending),
                int(stats_by_slug[s.slug]["tutorsCount"]),
                (s.name or "").lower(),
            ),
            reverse=True,
        )

    # Pagination (works on list as well)
    page = params.get("page", 1)
    limit = min(params.get("limit", 20), 50)  # max 50 per page
    paginator = Paginator(subjects, limit)
    page_obj = paginator.get_page(page)
    items = list(page_obj)

    pagination_meta = {
        "page": page_obj.number,
        "limit": limit,
        "total": paginator.count,
        "totalPages": paginator.num_pages,
        "hasNext": page_obj.has_next(),
        "hasPrev": page_obj.has_previous(),
    }

    # Listing header stats ("X subjects" / "Y tutors") for the filtered result set.
    filtered_slugs = [s.slug for s in subjects]
    if filtered_slugs:
        from courses.models import GroupCourse
        statuses = _published_course_statuses()
        tutors_total = (
            GroupCourse.objects.filter(
                subject__slug__in=filtered_slugs,
                status__in=statuses,
                tutor__status="approved",
            )
            .values("tutor_id")
            .distinct()
            .count()
        )
    else:
        tutors_total = 0

    listing_stats = {
        "subjectsCount": paginator.count,
        "tutorsCount": tutors_total,
        "subjectsCountLabel": f"{paginator.count}+",
        "tutorsCountLabel": f"{tutors_total}+",
    }

    page_stats_by_slug = {s.slug: stats_by_slug[s.slug] for s in items}
    return items, pagination_meta, listing_stats, page_stats_by_slug


def get_homepage_subject_cards(*, limit: int = 12) -> list[dict]:
    """Homepage: "Qualified teachers for each subject" cards.

    Returns a list of subjects ordered by qualified tutor count (desc).
    A "qualified" tutor here matches public tutor search requirements:
    approved tutor + published course.
    """
    limit = max(1, min(int(limit or 12), 24))
    from courses.models import GroupCourse
    statuses = _published_course_statuses()

    rows = (
        GroupCourse.objects.filter(
            status__in=statuses,
            tutor__status="approved",
        )
        .values("subject__slug")
        .annotate(tutors_count=Count("tutor_id", distinct=True))
        .order_by("-tutors_count", "subject__slug")
    )

    top = list(rows[:limit])
    if not top:
        # No offers yet: fall back to featured subjects so UI isn't empty in dev.
        featured = list(Subject.objects.filter(is_featured=True).order_by("name")[:limit])
        return [
            {
                "slug": s.slug,
                "name": s.name,
                "tutorsCount": 0,
                "tutorSearchParams": {"subject": s.slug},
            }
            for s in featured
        ]

    slugs = [r["subject__slug"] for r in top]
    subjects = {
        s.slug: s
        for s in Subject.objects.filter(slug__in=slugs).only("slug", "name")
    }

    items: list[dict] = []
    for r in top:
        slug = r["subject__slug"]
        subj = subjects.get(slug)
        if not subj:
            continue
        items.append(
            {
                "slug": subj.slug,
                "name": subj.name,
                "tutorsCount": int(r.get("tutors_count") or 0),
                # Frontend should navigate to tutor search page with these filters
                "tutorSearchParams": {"subject": subj.slug},
            }
        )

    return items

