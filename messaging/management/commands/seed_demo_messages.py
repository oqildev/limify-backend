from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from messaging.models import Conversation, Message

class Command(BaseCommand):
    help = "Seed a few chat messages between a student and a tutor"

    def add_arguments(self, parser):
        parser.add_argument("--student-phone", required=True)
        parser.add_argument("--tutor-phone", required=True)

    def handle(self, *args, **options):
        User = get_user_model()
        s = User.objects.get(phone=options["student_phone"])  # raise if not exists
        t = User.objects.get(phone=options["tutor_phone"])    # raise if not exists
        conv, _ = Conversation.objects.get_or_create(tutor=t, student=s)
        msgs = [
            (s, "Salom ustoz, bu hafta dars bo'ladimi?"),
            (t, "Salom! Ha, chorshanba kuni 17:00 bo'shman."),
            (s, "Ajoyib, 17:00 mos!"),
        ]
        for sender, body in msgs:
            Message.objects.create(conversation=conv, sender=sender, body=body)
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(msgs)} messages in conversation {conv.id}"))
