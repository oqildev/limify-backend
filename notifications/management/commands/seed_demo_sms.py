from django.core.management.base import BaseCommand
from django.utils import timezone
from django.contrib.auth import get_user_model
from notifications.models import SmsLog

class Command(BaseCommand):
    help = "Seed a demo SmsLog for a given user phone so notifications always show an item"

    def add_arguments(self, parser):
        parser.add_argument("--phone", dest="phone", required=True)
        parser.add_argument("--count", dest="count", type=int, default=1)

    def handle(self, *args, **options):
        phone = options["phone"]
        count = int(options.get("count") or 1)
        for i in range(count):
            SmsLog.objects.create(
                to_number=phone,
                provider="console",
                message_masked="****** — Limify tasdiqlash kodi",
                status=SmsLog.Status.SENT,
                sent_at=timezone.now(),
            )
        self.stdout.write(self.style.SUCCESS(f"Seeded {count} SmsLog item(s) for {phone}"))
