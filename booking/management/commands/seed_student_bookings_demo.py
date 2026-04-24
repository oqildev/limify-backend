"""LEGACY wrapper.

This command used to seed per-lesson bookings/offers.
The product is now monthly courses + subscriptions.

Use / delegate to: python manage.py seed_course_subscriptions_demo
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand


DEMO_STUDENT_PHONE = "+998900000010"
TUTOR1_PHONE = "+998900000011"
TUTOR2_PHONE = "+998900000012"


class Command(BaseCommand):
    help = "LEGACY: seed student demo. Delegates to course subscriptions demo seeder."

    def add_arguments(self, parser):  # noqa: D401
        parser.add_argument(
            "--reset", action="store_true", help="Delete existing demo data first"
        )
        parser.add_argument(
            "--student-phone", dest="student_phone", default=DEMO_STUDENT_PHONE,
            help=f"Student phone in E.164 (default: {DEMO_STUDENT_PHONE})",
        )
        parser.add_argument(
            "--password", dest="password", default="Passw0rd!",
            help="Password to set for student (and demo tutors)",
        )
        parser.add_argument(
            "--tutor1-phone", dest="tutor1_phone", default=TUTOR1_PHONE,
            help=f"Tutor #1 phone in E.164 (default: {TUTOR1_PHONE})",
        )
        parser.add_argument(
            "--tutor2-phone", dest="tutor2_phone", default=TUTOR2_PHONE,
            help=f"Tutor #2 phone in E.164 (default: {TUTOR2_PHONE})",
        )

    def handle(self, *args, **options):  # noqa: D401
        student_phone: str = options.get("student_phone") or DEMO_STUDENT_PHONE
        tutor1_phone: str = options.get("tutor1_phone") or TUTOR1_PHONE
        tutor2_phone: str = options.get("tutor2_phone") or TUTOR2_PHONE
        password: str = options.get("password") or "Passw0rd!"
        call_command(
            "seed_course_subscriptions_demo",
            reset=bool(options.get("reset")),
            password=password,
            student_phone=student_phone,
            tutor1_phone=tutor1_phone,
            tutor2_phone=tutor2_phone,
        )
        self.stdout.write(self.style.SUCCESS("Seeded demo data via course subscriptions seeder."))

