from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.core.cache import cache
from django.db.models import Avg, Count

from .models import Review


def _sync_tutor_rating_stats(tutor_user_id: int) -> None:
    """Sync denormalized tutor stats (rating, reviews_count) from Review rows."""
    try:
        from tutors.models import TutorProfile
    except Exception:
        return

    agg = Review.objects.filter(tutor_id=tutor_user_id).aggregate(a=Avg("rating"), c=Count("id"))
    avg = agg.get("a") or 0
    cnt = int(agg.get("c") or 0)

    try:
        TutorProfile.objects.filter(user_id=tutor_user_id).update(rating=avg, reviews_count=cnt)
    except Exception:
        return


@receiver(post_save, sender=Review)
def invalidate_reviews_cache_save(sender, instance: Review, **kwargs):
    cache.delete(f"reviews_summary:{instance.tutor_id}")
    _sync_tutor_rating_stats(instance.tutor_id)


@receiver(post_delete, sender=Review)
def invalidate_reviews_cache_delete(sender, instance: Review, **kwargs):
    cache.delete(f"reviews_summary:{instance.tutor_id}")
    _sync_tutor_rating_stats(instance.tutor_id)
