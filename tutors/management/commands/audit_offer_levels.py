from django.core.management.base import BaseCommand
from tutors.models import TutorSubjectOffer
from catalog.models import Subject, Level, LevelScheme


class Command(BaseCommand):
    help = "Audit TutorSubjectOffer.levels against Subject.level_scheme and optionally fix them"

    def add_arguments(self, parser):
        parser.add_argument("--fix", action="store_true", help="Apply automatic normalization")

    def handle(self, *args, **options):
        fix = options["fix"]
        total = 0
        fixed = 0
        errors = 0
        # Legacy slug corrections map (extend as needed)
        slug_fix = {
            "ielts_preperation": "ielts",
        }
        for offer in TutorSubjectOffer.objects.all():
            total += 1
            slug = slug_fix.get(offer.subject_id, offer.subject_id)
            subj = Subject.objects.filter(slug=slug).first()
            if not subj:
                self.stdout.write(self.style.ERROR(f"Unknown subject slug on offer {offer.id}: {offer.subject_id}"))
                errors += 1
                continue
            if slug != offer.subject_id and fix:
                offer.subject_id = slug
                offer.save(update_fields=["subject_id", "updated_at"])
            scheme = subj.level_scheme
            allowed = set(Level.objects.filter(scheme=scheme).values_list("code", flat=True)) if scheme != LevelScheme.NONE else set()
            original = list(offer.levels or [])
            if scheme == LevelScheme.NONE:
                if original:
                    if fix:
                        offer.levels = []
                        offer.save(update_fields=["levels", "updated_at"])
                        fixed += 1
                    else:
                        self.stdout.write(self.style.WARNING(f"Offer {offer.id}: NONE scheme but has levels {original}"))
                continue
            # normalize tokens
            new_levels = []
            expanded = False
            for lv in original:
                if not isinstance(lv, str):
                    continue
                t = lv.strip()
                if t.lower() in {"all", "any"}:
                    new_levels = sorted(allowed)
                    expanded = True
                    break
                if t in allowed and t not in new_levels:
                    new_levels.append(t)
            if set(new_levels) != set(original) or expanded:
                if fix:
                    offer.levels = new_levels
                    offer.save(update_fields=["levels", "updated_at"])
                    fixed += 1
                else:
                    self.stdout.write(self.style.WARNING(f"Offer {offer.id}: levels {original} -> {new_levels}"))
        self.stdout.write(self.style.SUCCESS(f"Audited {total} offers. Fixed: {fixed}, Errors: {errors}"))
