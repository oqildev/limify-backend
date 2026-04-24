from django.core.management.base import BaseCommand
from django.db.models import Count
from tutors.models import TutorSubjectOffer


class Command(BaseCommand):
    help = "Audit (and optionally fix) duplicate offers per tutor/subject"

    def add_arguments(self, parser):
        parser.add_argument("--fix", action="store_true", help="Deactivate duplicate offers, keep the latest active one")

    def handle(self, *args, **options):
        dup_groups = (
            TutorSubjectOffer.objects
            .values("tutor_id", "subject_id")
            .annotate(c=Count("id"))
            .filter(c__gt=1)
        )
        if not dup_groups:
            self.stdout.write(self.style.SUCCESS("No duplicates found."))
            return
        self.stdout.write(self.style.WARNING(f"Found {len(dup_groups)} duplicate groups"))
        fixed = 0
        if options.get("fix"):
            for g in dup_groups:
                qs = (TutorSubjectOffer.objects
                      .filter(tutor_id=g["tutor_id"], subject_id=g["subject_id"]) 
                      .order_by("-is_active", "-updated_at", "-id"))
                keep = qs.first()
                for extra in qs.exclude(id=keep.id):
                    if extra.is_active:
                        extra.is_active = False
                        extra.save(update_fields=["is_active", "updated_at"])
                        fixed += 1
            self.stdout.write(self.style.SUCCESS(f"Deactivated {fixed} duplicate offers"))
        else:
            for g in dup_groups:
                self.stdout.write(f"tutor={g['tutor_id']} subject={g['subject_id']} count={g['c']}")