"""LEGACY wrapper.

This command used to seed per-lesson bookings/offers.
The product is now monthly courses + subscriptions.

Delegates to: python manage.py seed_course_subscriptions_demo
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand

class Command(BaseCommand):
    help = "LEGACY: delegates to seed_course_subscriptions_demo (monthly courses + subscriptions)."

    def add_arguments(self, parser):
        parser.add_argument("--tutor-phone", dest="tutor_phone", default="+998900000001")
        parser.add_argument("--password", dest="password", default="Passw0rd!")
        parser.add_argument("--student-phone", dest="student_phone", default="+998900000002")
        parser.add_argument("--student2-phone", dest="student2_phone", default="+998900000003")
        parser.add_argument("--reset", action="store_true", help="Purge existing data for these users before seeding")

    def handle(self, *args, **options):
        tutor_phone = options.get("tutor_phone") or "+998900000001"
        password = options.get("password") or "Passw0rd!"
        student_phone = options.get("student_phone") or "+998900000002"
        student2_phone = options.get("student2_phone") or "+998900000003"

        call_command(
            "seed_course_subscriptions_demo",
            reset=bool(options.get("reset")),
            password=password,
            tutor_phone=tutor_phone,
            student_phone=student_phone,
            student2_phone=student2_phone,
        )
