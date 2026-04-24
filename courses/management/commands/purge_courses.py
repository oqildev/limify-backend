from __future__ import annotations

from dataclasses import dataclass

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from courses.models import (
    CourseSchedule,
    CourseSession,
    CourseSubscription,
    GroupCourse,
    SessionParticipant,
    SubscriptionPayment,
)


@dataclass(frozen=True)
class PurgeCounts:
    courses: int
    schedules: int
    sessions: int
    subscriptions: int
    participants: int
    payments: int


class Command(BaseCommand):
    help = (
        "Deletes GroupCourse rows and all dependent courses data (schedules/sessions/"
        "subscriptions/participants/payments). Use --dry-run to preview."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--tutor-id",
            dest="tutor_id",
            default=None,
            help="Only delete courses belonging to this tutor UUID.",
        )
        parser.add_argument(
            "--course-id",
            dest="course_id",
            default=None,
            help="Only delete a single course UUID.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Print what would be deleted without deleting.",
        )
        parser.add_argument(
            "--yes",
            action="store_true",
            help="Required to actually delete. Without it, command aborts.",
        )

    def handle(self, *args, **options):
        tutor_id = options.get("tutor_id")
        course_id = options.get("course_id")
        dry_run = bool(options.get("dry_run"))
        yes = bool(options.get("yes"))

        if tutor_id and course_id:
            raise CommandError("Use only one of --tutor-id or --course-id.")

        courses_qs = GroupCourse.objects.all()
        if tutor_id:
            courses_qs = courses_qs.filter(tutor_id=tutor_id)
        if course_id:
            courses_qs = courses_qs.filter(id=course_id)

        counts = self._get_counts(courses_qs)
        self.stdout.write(self.style.MIGRATE_HEADING("Courses purge preview"))
        self.stdout.write(
            f"courses={counts.courses} schedules={counts.schedules} sessions={counts.sessions} "
            f"subscriptions={counts.subscriptions} participants={counts.participants} payments={counts.payments}"
        )

        if counts.courses == 0:
            self.stdout.write(self.style.WARNING("Nothing to delete."))
            return

        if dry_run:
            self.stdout.write(self.style.SUCCESS("Dry-run complete (no changes made)."))
            return

        if not yes:
            raise CommandError(
                "Refusing to delete without --yes. Re-run with --dry-run first, then add --yes."
            )

        with transaction.atomic():
            deleted_count, deleted_by_model = courses_qs.delete()

        self.stdout.write(self.style.SUCCESS(f"Deleted total rows: {deleted_count}"))
        for model_label, model_count in sorted(deleted_by_model.items()):
            self.stdout.write(f"- {model_label}: {model_count}")

    def _get_counts(self, courses_qs) -> PurgeCounts:
        course_ids_qs = courses_qs.values_list("id", flat=True)

        schedules = CourseSchedule.objects.filter(course_id__in=course_ids_qs).count()
        sessions = CourseSession.objects.filter(course_id__in=course_ids_qs).count()
        subscriptions = CourseSubscription.objects.filter(course_id__in=course_ids_qs).count()

        subscription_ids_qs = CourseSubscription.objects.filter(
            course_id__in=course_ids_qs
        ).values_list("id", flat=True)

        participants = SessionParticipant.objects.filter(
            subscription_id__in=subscription_ids_qs
        ).count()
        payments = SubscriptionPayment.objects.filter(
            subscription_id__in=subscription_ids_qs
        ).count()

        return PurgeCounts(
            courses=courses_qs.count(),
            schedules=schedules,
            sessions=sessions,
            subscriptions=subscriptions,
            participants=participants,
            payments=payments,
        )
