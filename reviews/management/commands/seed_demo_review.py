from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from booking.models import Booking
from reviews.models import Review

class Command(BaseCommand):
    help = "Create a demo review for a completed booking if missing"

    def add_arguments(self, parser):
        parser.add_argument("--booking-id", required=True)
        parser.add_argument("--rating", type=int, default=5)
        parser.add_argument("--comment", default="Zo'r dars uchun rahmat!")

    def handle(self, *args, **opts):
        b = Booking.objects.get(id=opts["booking_id"])  # raise if not exists
        if hasattr(b, "review"):
            self.stdout.write("Review already exists")
            return
        Review.objects.create(
            booking=b,
            tutor=b.tutor,
            student=b.student,
            rating=int(opts["rating"]),
            comment=opts["comment"],
        )
        self.stdout.write(self.style.SUCCESS(f"Review created for booking {b.id}"))
