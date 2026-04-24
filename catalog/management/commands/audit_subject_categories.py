import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db.models import Count

from catalog.models import Subject, SubjectCategory


class Command(BaseCommand):
    help = "Audit Subject.category values and optionally fix them using a JSON mapping."

    def add_arguments(self, parser):
        parser.add_argument(
            "--mapping",
            type=str,
            default="",
            help='Path to JSON file mapping subject slug -> category value (e.g. {"english": "Languages"}).',
        )
        parser.add_argument(
            "--fix",
            action="store_true",
            help="Apply updates from --mapping (dry-run by default).",
        )
        parser.add_argument(
            "--only-other",
            action="store_true",
            help="Only include subjects currently in category=Other when applying mapping.",
        )

    def handle(self, *args, **options):
        self.stdout.write("Category counts:")
        for row in Subject.objects.values("category").annotate(c=Count("id")).order_by("-c"):
            self.stdout.write(f"- {row['category']}: {row['c']}")

        mapping_path = (options.get("mapping") or "").strip()
        if not mapping_path:
            self.stdout.write("\nNo --mapping provided. Audit complete.")
            self.stdout.write("Tip: generate a mapping JSON and re-run with --fix.")
            return

        p = Path(mapping_path)
        if not p.exists():
            raise SystemExit(f"Mapping file not found: {mapping_path}")

        mapping = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(mapping, dict):
            raise SystemExit("Mapping JSON must be an object: {slug: category}")

        valid_categories = {v for v, _ in SubjectCategory.choices}
        invalid = sorted({c for c in mapping.values() if c not in valid_categories})
        if invalid:
            raise SystemExit(f"Invalid category values in mapping: {invalid}. Valid: {sorted(valid_categories)}")

        only_other = bool(options.get("only_other"))
        to_update = []
        for slug, category in mapping.items():
            if not isinstance(slug, str) or not slug:
                continue
            subj = Subject.objects.filter(slug=slug).only("id", "slug", "category").first()
            if not subj:
                self.stdout.write(self.style.WARNING(f"Unknown slug in mapping: {slug}"))
                continue
            if only_other and subj.category != SubjectCategory.OTHER:
                continue
            if subj.category == category:
                continue
            to_update.append((subj.id, subj.slug, subj.category, category))

        if not to_update:
            self.stdout.write("\nNo changes needed.")
            return

        self.stdout.write("\nPlanned updates:")
        for _id, slug, old, new in to_update[:200]:
            self.stdout.write(f"- {slug}: {old} -> {new}")
        if len(to_update) > 200:
            self.stdout.write(f"... and {len(to_update) - 200} more")

        if not options.get("fix"):
            self.stdout.write("\nDry-run only. Re-run with --fix to apply.")
            return

        updated = 0
        for _id, slug, old, new in to_update:
            Subject.objects.filter(id=_id).update(category=new)
            updated += 1

        self.stdout.write(self.style.SUCCESS(f"\nUpdated {updated} subjects."))
