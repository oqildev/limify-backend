from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = (
        "[REMOVED] Legacy booking-based seed was removed. "
        "Use seed_course_subscriptions_demo / seed_full_demo instead."
    )

    def handle(self, *args, **opts):
        raise CommandError(
            "seed_student_lessons_history was removed because the product model is now subscription course sessions "
            "(group + individual courses), not Booking-based lessons. "
            "Use: python manage.py seed_course_subscriptions_demo (or seed_full_demo)."
        )
