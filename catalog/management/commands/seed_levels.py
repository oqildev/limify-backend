from django.core.management.base import BaseCommand
from catalog.models import Level, LevelScheme


LEVELS = {
    LevelScheme.CEFR: [
        ("A1", "A1 Beginner"),
        ("A2", "A2 Elementary"),
        ("B1", "B1 Intermediate"),
        ("B2", "B2 Upper-Intermediate"),
        ("C1", "C1 Advanced"),
        ("C2", "C2 Proficient"),
    ],
    LevelScheme.AGEBAND: [
        ("kids", "Kids"),
        ("teens", "Teens"),
        ("adults", "Adults"),
    ],
    LevelScheme.GENERIC3: [
        ("beginner", "Beginner"),
        ("intermediate", "Intermediate"),
        ("advanced", "Advanced"),
    ],
    LevelScheme.K12: [(f"grade_{i}", f"Grade {i}") for i in range(1, 12)],
}


class Command(BaseCommand):
    help = "Seed base level codes for all schemes"

    def handle(self, *args, **options):
        created = 0
        order = 0
        for scheme, items in LEVELS.items():
            order = 0
            for code, label in items:
                _, was = Level.objects.get_or_create(scheme=scheme, code=code, defaults={"label": label, "order": order})
                if was:
                    created += 1
                order += 1
        self.stdout.write(self.style.SUCCESS(f"Seeded levels. Newly created: {created}"))
