# students/models.py
from django.db import models
from django.conf import settings

class StudentProfile(models.Model):
    LEVEL_CHOICES = [
        ("beginner", "Beginner"),
        ("elementary", "Elementary"),
        ("intermediate", "Intermediate"),
        ("advanced", "Advanced"),
        ("expert", "Expert"),
    ]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_profile")
    first_name = models.CharField(max_length=60, blank=True)
    last_name = models.CharField(max_length=60, blank=True)
    avatar_url = models.URLField(blank=True)
    birth_date = models.DateField(null=True, blank=True)
    location = models.CharField(max_length=120, blank=True)
    timezone = models.CharField(max_length=64, default="UTC", help_text="Student's timezone (e.g., 'Asia/Tashkent')")

    # step4
    goals = models.TextField(blank=True)
    level = models.CharField(max_length=20, choices=LEVEL_CHOICES, blank=True)
    subject_slugs = models.JSONField(default=list)  # ["english","ielts",...]

    status = models.CharField(max_length=16, default="draft")  # draft|active
    created_at = models.DateTimeField(auto_now_add=True)
