from __future__ import annotations

from datetime import timedelta

from django.db import migrations


def forwards(apps, schema_editor):
    Review = apps.get_model("reviews", "Review")
    Booking = apps.get_model("booking", "Booking")
    SessionParticipant = apps.get_model("courses", "SessionParticipant")

    # We observed legacy Booking times can differ from CourseSession times
    # (e.g., seed data). This migration retries unmatched rows using a
    # wider start window and a scored best-match selection.
    start_window = timedelta(hours=3)

    # Only accept if the best candidate is reasonably close.
    max_score_seconds = 2 * 60 * 60  # 2 hours (start diff + end diff)

    # If two candidates are too close in score, skip (avoid mis-linking).
    ambiguity_margin_seconds = 10 * 60  # 10 minutes

    qs = (
        Review.objects.filter(session_participant__isnull=True)
        .filter(booking__isnull=False)
        .only("id", "booking_id", "student_id", "tutor_id")
    )

    for r in qs.iterator(chunk_size=500):
        if not r.booking_id:
            continue

        b = (
            Booking.objects.filter(id=r.booking_id)
            .only("id", "student_id", "tutor_id", "start_at", "end_at")
            .first()
        )
        if not b:
            continue

        if b.student_id != r.student_id or b.tutor_id != r.tutor_id:
            continue

        start_from = b.start_at - start_window
        start_to = b.start_at + start_window

        candidates = (
            SessionParticipant.objects.filter(
                subscription__student_id=r.student_id,
                session__course__tutor__user_id=r.tutor_id,
                session__start_at__gte=start_from,
                session__start_at__lte=start_to,
                review__isnull=True,
            )
            .select_related("session")
            .order_by("session__start_at")[:50]
        )

        scores: list[tuple[float, float, float, int]] = []
        for sp in candidates:
            sess = getattr(sp, "session", None)
            if not sess:
                continue
            try:
                start_diff = abs((sess.start_at - b.start_at).total_seconds())
                end_diff = abs((sess.end_at - b.end_at).total_seconds())
            except Exception:
                continue
            scores.append((start_diff + end_diff, start_diff, end_diff, sp.id))

        if not scores:
            continue

        scores.sort(key=lambda x: x[0])
        best_score, _best_start, _best_end, best_id = scores[0]

        if best_score > max_score_seconds:
            continue

        if len(scores) > 1 and (scores[1][0] - best_score) < ambiguity_margin_seconds:
            continue

        Review.objects.filter(id=r.id, session_participant__isnull=True).update(
            session_participant_id=best_id
        )


class Migration(migrations.Migration):
    dependencies = [
        ("reviews", "0006_backfill_review_session_participant"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
