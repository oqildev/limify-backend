from __future__ import annotations

from datetime import time

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from catalog.models import Level, LevelScheme, Subject, SubjectCategory
from students.models import StudentProfile
from tutors.models import TutorProfile

from courses.models import CourseSchedule, CourseSubscription, GroupCourse
from courses.services import CourseSessionGenerator, SubscriptionService


class Command(BaseCommand):
    help = "Seed demo data for monthly courses + subscriptions (replaces legacy per-lesson booking demos)"

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing demo data first")
        parser.add_argument("--password", dest="password", default="Passw0rd!", help="Password for demo users")

        # Tutor demo (single tutor)
        parser.add_argument("--tutor-phone", dest="tutor_phone", default=None)
        parser.add_argument("--student-phone", dest="student_phone", default=None)
        parser.add_argument("--student2-phone", dest="student2_phone", default=None)

        # Student demo (two tutors)
        parser.add_argument("--tutor1-phone", dest="tutor1_phone", default=None)
        parser.add_argument("--tutor2-phone", dest="tutor2_phone", default=None)

    def _ensure_catalog(self) -> Subject:
        subj, created = Subject.objects.get_or_create(
            slug="english",
            defaults={"name": "English", "level_scheme": LevelScheme.CEFR, "category": SubjectCategory.LANGUAGES},
        )
        if not created and subj.category != SubjectCategory.LANGUAGES:
            subj.category = SubjectCategory.LANGUAGES
            subj.save(update_fields=["category"])

        for order, code, label in [
            (1, "A1", "Beginner"),
            (2, "A2", "Elementary"),
            (3, "B1", "Intermediate"),
            (4, "B2", "Upper-Intermediate"),
            (5, "C1", "Advanced"),
            (6, "C2", "Proficient"),
        ]:
            Level.objects.get_or_create(
                scheme=LevelScheme.CEFR,
                code=code,
                defaults={"label": label, "order": order},
            )

        return subj

    def _purge(self, User, phones: list[str]):
        users = list(User.objects.filter(phone__in=[p for p in phones if p]))
        if not users:
            return
        user_ids = [u.id for u in users]

        tutor_profiles = list(TutorProfile.objects.filter(user_id__in=user_ids))
        tutor_profile_ids = [tp.id for tp in tutor_profiles]

        # Subscriptions (cascade to payments/participants)
        CourseSubscription.objects.filter(student_id__in=user_ids).delete()
        # Courses (cascade to schedules/sessions/classrooms)
        GroupCourse.objects.filter(tutor_id__in=tutor_profile_ids).delete()

    def _create_user(self, User, phone: str, password: str, first: str, last: str):
        u, _ = User.objects.get_or_create(phone=phone, defaults={"first_name": first, "last_name": last})
        u.set_password(password)
        u.save(update_fields=["password"])
        return u

    def _create_tutor_profile(self, user, *, headline: str):
        tp, _ = TutorProfile.objects.update_or_create(
            user=user,
            defaults={
                "first_name": user.first_name,
                "last_name": user.last_name,
                "headline": headline,
                "bio": "Demo tutor profile.",
                "experience_years": "3-5",
                "languages": ["en", "uz"],
                "timezone": "Asia/Tashkent",
                "status": "approved",
                "kyc_status": "verified",
                "rating": 4.7,
                "reviews_count": 10,
                "students_count": 0,
                "lessons_count": 0,
            },
        )
        return tp

    def _create_student_profile(self, user):
        StudentProfile.objects.get_or_create(
            user=user,
            defaults={
                "status": "active",
                "timezone": "Asia/Tashkent",
                "goals": "Demo goals",
                "level": "intermediate",
                "subject_slugs": ["english"],
            },
        )

    def _create_course(self, tp: TutorProfile, subject: Subject, *, title: str, monthly_price_uzs: int) -> GroupCourse:
        course = GroupCourse.objects.create(
            tutor=tp,
            course_type=GroupCourse.CourseType.INDIVIDUAL,
            title=title,
            description="Demo course description.",
            subject=subject,
            levels=["A2", "B1"],
            duration_months=GroupCourse.DurationMonths.THREE,
            lessons_per_week=2,
            lesson_duration_minutes=60,
            max_students=1,
            min_students=1,
            monthly_price_uzs=monthly_price_uzs,
            start_date=(timezone.now().date() + timezone.timedelta(days=1)),
            status=GroupCourse.Status.DRAFT,
        )

        # Simple schedule: Mon/Wed 18:00
        CourseSchedule.objects.bulk_create(
            [
                CourseSchedule(course=course, weekday=0, start_time=time(18, 0)),
                CourseSchedule(course=course, weekday=2, start_time=time(18, 0)),
            ],
            ignore_conflicts=True,
        )

        # Publish + generate sessions
        generator = CourseSessionGenerator(course)
        generator.generate_all_sessions()
        course.status = GroupCourse.Status.PUBLISHED
        course.save(update_fields=["status", "updated_at"])

        return course

    def handle(self, *args, **options):
        User = get_user_model()
        password: str = options.get("password") or "Passw0rd!"

        # Resolve which mode we are in based on args
        tutor_phone = options.get("tutor_phone")
        tutor1_phone = options.get("tutor1_phone")
        tutor2_phone = options.get("tutor2_phone")

        student_phone = options.get("student_phone")
        student2_phone = options.get("student2_phone")

        phones_to_purge = [tutor_phone, tutor1_phone, tutor2_phone, student_phone, student2_phone]

        with transaction.atomic():
            if options.get("reset"):
                self._purge(User, phones_to_purge)

            subject = self._ensure_catalog()

            # Defaults for demos if not passed
            if tutor_phone and (student_phone or student2_phone):
                # Tutor demo (one tutor, one or two students)
                if not student_phone:
                    student_phone = "+998900000002"
                if not student2_phone:
                    student2_phone = "+998900000003"

                tutor = self._create_user(User, tutor_phone, password, "Tutor", "Demo")
                student = self._create_user(User, student_phone, password, "Student", "One")
                student2 = self._create_user(User, student2_phone, password, "Student", "Two")

                tp = self._create_tutor_profile(tutor, headline="English Tutor")
                self._create_student_profile(student)
                self._create_student_profile(student2)

                course = self._create_course(tp, subject, title="General English (1:1)", monthly_price_uzs=250_000)
                SubscriptionService.create_subscription(course=course, student=student)
                SubscriptionService.create_subscription(course=course, student=student2)

                self.stdout.write(self.style.SUCCESS("Seeded tutor demo: course + subscriptions."))
                return

            # Student demo (two tutors, one student)
            if not tutor1_phone:
                tutor1_phone = "+998900000011"
            if not tutor2_phone:
                tutor2_phone = "+998900000012"
            if not student_phone:
                student_phone = "+998900000010"

            student = self._create_user(User, student_phone, password, "Student", "Demo")
            self._create_student_profile(student)

            tutor1 = self._create_user(User, tutor1_phone, password, "Tutor", "Alpha")
            tutor2 = self._create_user(User, tutor2_phone, password, "Tutor", "Beta")

            tp1 = self._create_tutor_profile(tutor1, headline="English Tutor")
            tp2 = self._create_tutor_profile(tutor2, headline="IELTS Coach")

            course1 = self._create_course(tp1, subject, title="General English (1:1)", monthly_price_uzs=250_000)
            course2 = self._create_course(tp2, subject, title="IELTS Prep (1:1)", monthly_price_uzs=350_000)

            SubscriptionService.create_subscription(course=course1, student=student)
            SubscriptionService.create_subscription(course=course2, student=student)

            self.stdout.write(self.style.SUCCESS("Seeded student demo: two courses + subscriptions."))
