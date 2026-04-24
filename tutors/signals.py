from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver
from .models import TutorProfile
from .presence import set_online, set_offline


@receiver(user_logged_in)
def _on_login(sender, request, user, **kwargs):  # pragma: no cover
    # Only for tutors, set short TTL presence; clients should keep pinging via /v1/tutors/me/presence
    try:
        if TutorProfile.objects.filter(user_id=user.id).exists():
            set_online(user.id)  # default TTL (3 min)
    except Exception:
        pass


@receiver(user_logged_out)
def _on_logout(sender, request, user, **kwargs):  # pragma: no cover
    try:
        if user and TutorProfile.objects.filter(user_id=user.id).exists():
            set_offline(user.id)
    except Exception:
        pass
