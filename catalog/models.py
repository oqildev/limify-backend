from django.db import models
from django.utils.text import slugify


class LevelScheme(models.TextChoices):
    CEFR = "CEFR", "CEFR (A1–C2)"
    AGEBAND = "AGEBAND", "Age bands (kids/teens/adults)"
    GENERIC3 = "GENERIC3", "Beginner/Intermediate/Advanced"
    K12 = "K12", "School grades (1–11)"
    NONE = "NONE", "No levels"

class SubjectCategory(models.TextChoices):
    LANGUAGES = "Languages", "Languages"
    MATHEMATICS = "Mathematics", "Mathematics"
    COMPUTER_SCIENCE = "Computer Science", "Computer Science"
    TEST_PREPARATION = "Test Preparation", "Test Preparation"
    SCIENCE = "Science", "Science"
    SOCIAL_STUDIES = "Social Studies", "Social Studies"
    ARTS = "Arts", "Arts"
    OTHER = "Other", "Other"


class Subject(models.Model):
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    description = models.TextField(blank=True)
    category = models.CharField(
        max_length=50,
        choices=SubjectCategory.choices,
        default=SubjectCategory.OTHER,
    )
    icon = models.CharField(max_length=64, blank=True, help_text="Icon identifier or name for frontend")
    is_featured = models.BooleanField(default=False, help_text="Show as featured subject")
    is_trending = models.BooleanField(default=False, help_text="Show as trending subject")
    level_scheme = models.CharField(
        max_length=20,
        choices=LevelScheme.choices,
        default=LevelScheme.CEFR,
    )

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["category"]),
            models.Index(fields=["is_featured", "is_trending"]),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:140]
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class Level(models.Model):
    scheme = models.CharField(max_length=20, choices=LevelScheme.choices)
    code = models.CharField(max_length=20)
    label = models.CharField(max_length=50)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        unique_together = ("scheme", "code")
        ordering = ["scheme", "order"]
        indexes = [
            models.Index(fields=["scheme", "order"], name="idx_level_scheme_order"),
            models.Index(fields=["scheme", "code"], name="idx_level_scheme_code"),
        ]

    def __str__(self) -> str:
        return f"{self.scheme}:{self.code}"


class Tag(models.Model):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=80, unique=True, blank=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:80]
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name
