from django.apps import AppConfig


class TutorsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "tutors"

    def ready(self):  # pragma: no cover
        # Register auth signals to toggle presence on login/logout
        from . import signals  # noqa: F401
