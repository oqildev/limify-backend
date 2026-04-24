from django.core.management.base import BaseCommand

from catalog.models import Subject, LevelScheme, SubjectCategory

BASIC_SUBJECTS = [
    # Languages
    {
        "name": "English",
        "slug": "english",
        "scheme": LevelScheme.CEFR,
        "category": SubjectCategory.LANGUAGES,
        "icon": "globe",
        "description": "Grammar, vocabulary, conversation, and academic writing",
        "is_featured": True,
        "is_trending": False,
    },
    {
        "name": "Russian",
        "slug": "russian",
        "scheme": LevelScheme.CEFR,
        "category": SubjectCategory.LANGUAGES,
        "icon": "language",
        "description": "Speaking, writing, and exam prep",
    },
    {
        "name": "Uzbek",
        "slug": "uzbek",
        "scheme": LevelScheme.CEFR,
        "category": SubjectCategory.LANGUAGES,
        "icon": "language",
        "description": "Conversation and grammar",
    },

    # Math
    {
        "name": "Algebra",
        "slug": "algebra",
        "scheme": LevelScheme.K12,
        "category": SubjectCategory.MATHEMATICS,
        "icon": "calculator",
        "description": "Master algebraic equations, functions, and problem-solving techniques",
        "is_featured": True,
        "is_trending": False,
    },
    {
        "name": "Geometry",
        "slug": "geometry",
        "scheme": LevelScheme.K12,
        "category": SubjectCategory.MATHEMATICS,
        "icon": "shapes",
        "description": "Angles, triangles, circles, and proofs",
    },
    {
        "name": "Calculus",
        "slug": "calculus",
        "scheme": LevelScheme.GENERIC3,
        "category": SubjectCategory.MATHEMATICS,
        "icon": "function",
        "description": "Derivatives, integrals, and applications",
    },

    # Computer Science
    {
        "name": "Programming",
        "slug": "programming",
        "scheme": LevelScheme.GENERIC3,
        "category": SubjectCategory.COMPUTER_SCIENCE,
        "icon": "code",
        "description": "Python, JavaScript, Java, C++, and more programming languages",
        "is_featured": True,
        "is_trending": True,
    },
    {
        "name": "Python",
        "slug": "python",
        "scheme": LevelScheme.GENERIC3,
        "category": SubjectCategory.COMPUTER_SCIENCE,
        "icon": "python",
        "description": "From basics to backend and data tasks",
        "is_trending": True,
    },
    {
        "name": "JavaScript",
        "slug": "javascript",
        "scheme": LevelScheme.GENERIC3,
        "category": SubjectCategory.COMPUTER_SCIENCE,
        "icon": "javascript",
        "description": "Web fundamentals, React, and backend basics",
    },

    # Test prep
    {
        "name": "IELTS",
        "slug": "ielts",
        "scheme": LevelScheme.CEFR,
        "category": SubjectCategory.TEST_PREPARATION,
        "icon": "graduation-cap",
        "description": "Comprehensive IELTS preparation for all four skills",
        "is_featured": True,
        "is_trending": False,
    },
    {
        "name": "TOEFL",
        "slug": "toefl",
        "scheme": LevelScheme.CEFR,
        "category": SubjectCategory.TEST_PREPARATION,
        "icon": "certificate",
        "description": "Reading, listening, speaking, writing",
    },
    {
        "name": "SAT Math",
        "slug": "sat_math",
        "scheme": LevelScheme.GENERIC3,
        "category": SubjectCategory.TEST_PREPARATION,
        "icon": "target",
        "description": "SAT math topics and practice",
    },

    # Science
    {
        "name": "Physics",
        "slug": "physics",
        "scheme": LevelScheme.K12,
        "category": SubjectCategory.SCIENCE,
        "icon": "atom",
        "description": "Mechanics, electricity, and exam prep",
    },
    {
        "name": "Chemistry",
        "slug": "chemistry",
        "scheme": LevelScheme.K12,
        "category": SubjectCategory.SCIENCE,
        "icon": "flask",
        "description": "Organic and inorganic chemistry",
    },
    {
        "name": "Biology",
        "slug": "biology",
        "scheme": LevelScheme.K12,
        "category": SubjectCategory.SCIENCE,
        "icon": "leaf",
        "description": "Cell biology, genetics, and exam prep",
    },

    # Social studies
    {
        "name": "History",
        "slug": "history",
        "scheme": LevelScheme.GENERIC3,
        "category": SubjectCategory.SOCIAL_STUDIES,
        "icon": "book",
        "description": "World history and school curriculum",
    },
    {
        "name": "Geography",
        "slug": "geography",
        "scheme": LevelScheme.GENERIC3,
        "category": SubjectCategory.SOCIAL_STUDIES,
        "icon": "map",
        "description": "Physical and human geography",
    },
]

class Command(BaseCommand):
    help = "Seed base subjects into catalog.Subject"

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete seeded subjects (by slug) before re-creating them.",
        )

    def handle(self, *args, **options):
        if options.get("reset"):
            slugs = [it["slug"] for it in BASIC_SUBJECTS]
            deleted, _ = Subject.objects.filter(slug__in=slugs).delete()
            self.stdout.write(self.style.WARNING(f"Reset: deleted {deleted} objects"))

        created = 0
        for item in BASIC_SUBJECTS:
            defaults = {
                "name": item["name"],
                "level_scheme": item.get("scheme", LevelScheme.CEFR),
                "category": item.get("category", SubjectCategory.OTHER),
                "icon": item.get("icon", ""),
                "description": item.get("description", ""),
                "is_featured": bool(item.get("is_featured", False)),
                "is_trending": bool(item.get("is_trending", False)),
            }
            obj, was_created = Subject.objects.get_or_create(slug=item["slug"], defaults=defaults)
            if not was_created:
                # Upsert demo fields for dev consistency.
                updates = []
                for field, value in defaults.items():
                    if getattr(obj, field) != value:
                        setattr(obj, field, value)
                        updates.append(field)
                if updates:
                    obj.save(update_fields=updates)
            if was_created:
                created += 1
        self.stdout.write(self.style.SUCCESS(f"Seeded subjects. Newly created: {created}"))
