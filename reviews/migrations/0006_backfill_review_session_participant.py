from __future__ import annotations

from datetime import timedelta

from django.db import migrations


def forwards(apps, schema_editor):
    Review = apps.get_model("reviews", "Review")
    Booking = apps.get_model("booking", "Booking")
    SessionParticipant = apps.get_model("courses", "SessionParticipant")

    # Best-effort matching window. We avoid creating new sessions/participants.
    start_delta = timedelta(minutes=15)
    end_delta = timedelta(minutes=15)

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
            # Booking deleted; keep legacy review as-is.
            continue

        # Safety: only map when tutor/student match.
        if b.student_id != r.student_id or b.tutor_id != r.tutor_id:
            continue

        start_from = b.start_at - start_delta
        start_to = b.start_at + start_delta
        end_from = b.end_at - end_delta
        end_to = b.end_at + end_delta

        candidates = (
            SessionParticipant.objects.filter(
                subscription__student_id=r.student_id,
                session__course__tutor__user_id=r.tutor_id,
                session__start_at__gte=start_from,
                session__start_at__lte=start_to,
                session__end_at__gte=end_from,
                session__end_at__lte=end_to,
                review__isnull=True,
            )
            .select_related("session")
            .order_by("session__start_at")[:10]
        )

        best = None
        best_score = None
        for sp in candidates:
            sess = getattr(sp, "session", None)
            if not sess:
                continue
            try:
                score = abs((sess.start_at - b.start_at).total_seconds()) + abs(
                    (sess.end_at - b.end_at).total_seconds()
                )
            except Exception:
                continue
            if best_score is None or score < best_score:
                best = sp
                best_score = score

        if not best:
            continue

        Review.objects.filter(id=r.id).update(session_participant_id=best.id)


class Migration(migrations.Migration):
    dependencies = [
        ("reviews", "0005_review_session_participant_alter_review_booking"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
