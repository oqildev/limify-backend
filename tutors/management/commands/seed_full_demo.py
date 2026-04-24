from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from typing import Iterable

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Avg, Count
from django.utils import timezone

from booking.models import Booking
from catalog.models import Level, LevelScheme, Subject, SubjectCategory
from courses.models import CourseSchedule, CourseSession, CourseSubscription, GroupCourse, SessionParticipant
from courses.services import CourseSessionGenerator, SubscriptionService
from messaging.models import Conversation, Message
from promotions.models import PromoCampaign, PromoCreative
from reviews.models import Review, ReviewHelpful
from students.models import StudentProfile
from tutors.models import TutorProfile, TutorQualification, TutorResource, TutorVideoIntro


DEMO_PHONE_PREFIX = "+998900090"  # demo phones are +998900090XXX
DEFAULT_AVATAR_URL = "https://placehold.net/avatar.svg"


@dataclass(frozen=True)
class DemoTutorSpec:
    first_name: str
    last_name: str
    headline: str
    bio: str
    city: str
    country: str
    experience_years: str
    languages: list[str]
    exam_tags: list[str]


TUTOR_SPECS: list[DemoTutorSpec] = [
    DemoTutorSpec(
        first_name="Aziza",
        last_name="Fozilova",
        headline="Certified English tutor",
        bio=(
            "Men ingliz tilini 5+ yil davomida o'rgataman. IELTS tayyorlov, umumiy ingliz va "
            "suhbat amaliyoti bo'yicha yordam beraman. Darslarimda aniq reja va doimiy feedback bo'ladi."
        ),
        city="Toshkent",
        country="O‘zbekiston",
        experience_years="3-5",
        languages=["uz", "en"],
        exam_tags=["IELTS"],
    ),
    DemoTutorSpec(
        first_name="Jasur",
        last_name="Karimov",
        headline="Matematika va Algebra bo‘yicha mentor",
        bio=(
            "Men maktab va abituriyentlar uchun matematika, algebra va geometriyani sodda usulda tushuntiraman. "
            "Har darsda misollar, uy vazifa va progress tracking bo‘ladi."
        ),
        city="Samarqand",
        country="O‘zbekiston",
        experience_years="6-10",
        languages=["uz", "ru"],
        exam_tags=["DTM"],
    ),
    DemoTutorSpec(
        first_name="Madina",
        last_name="Yuldasheva",
        headline="Rus tili (A1–C1) — speaking va grammatika",
        bio=(
            "Rus tilida speaking va grammatika bo‘yicha individual va guruh darslar o‘tkazaman. "
            "Darslar amaliyotga boy: dialoglar, audio, mini-testlar."
        ),
        city="Buxoro",
        country="O‘zbekiston",
        experience_years="3-5",
        languages=["uz", "ru"],
        exam_tags=[],
    ),
    DemoTutorSpec(
        first_name="Sardor",
        last_name="Nazarov",
        headline="Python/Django mentor — real projectlar",
        bio=(
            "Python va Django bo‘yicha 1:1 mentorlik qilaman. Portfolio uchun kichik loyihalar, code review va "
            "intervyu tayyorgarligi."
        ),
        city="Farg‘ona",
        country="O‘zbekiston",
        experience_years="1-2",
        languages=["uz", "en"],
        exam_tags=["Interview"],
    ),
    DemoTutorSpec(
        first_name="Zarina",
        last_name="Islomova",
        headline="IELTS Speaking coach",
        bio=(
            "IELTS Speaking bo‘yicha strukturali tayyorgarlik: band descriptors, templates, pronunciation. "
            "Har darsdan keyin aniq tavsiyalar beraman."
        ),
        city="Namangan",
        country="O‘zbekiston",
        experience_years="6-10",
        languages=["uz", "en"],
        exam_tags=["IELTS"],
    ),
    DemoTutorSpec(
        first_name="Kamron",
        last_name="Usmonov",
        headline="Fizika — nazariya va masalalar",
        bio=(
            "Fizika bo‘yicha masalalar yechish, nazariyani mustahkamlash va imtihonlarga tayyorgarlik. "
            "Formulalar bilan ishlashni tizimli o‘rgataman."
        ),
        city="Andijon",
        country="O‘zbekiston",
        experience_years="3-5",
        languages=["uz", "ru"],
        exam_tags=["DTM"],
    ),
]


def _chunks(items: list, size: int) -> Iterable[list]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


class Command(BaseCommand):
    help = (
        "Seed a full demo dataset: 12 approved tutors with rich profiles, 4 courses each, "
        "subscriptions/sessions/attendance, bookings+reviews+messages."
    )

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing demo data for demo phones first")
        parser.add_argument("--password", default="Passw0rd!", help="Password for demo users")
        parser.add_argument("--tutors", type=int, default=12, help="How many tutors to create")
        parser.add_argument("--courses-per-tutor", type=int, default=4, help="How many courses per tutor")
        parser.add_argument("--students", type=int, default=36, help="How many demo students to create")

    def _ensure_catalog(self) -> list[Subject]:
        subjects = [
            ("English", "english", SubjectCategory.LANGUAGES, LevelScheme.CEFR),
            ("Mathematics", "mathematics", SubjectCategory.MATHEMATICS, LevelScheme.GENERIC3),
            ("Physics", "physics", SubjectCategory.SCIENCE, LevelScheme.GENERIC3),
            ("Russian", "russian", SubjectCategory.LANGUAGES, LevelScheme.CEFR),
            ("Computer Science", "computer-science", SubjectCategory.COMPUTER_SCIENCE, LevelScheme.GENERIC3),
            ("IELTS", "ielts", SubjectCategory.TEST_PREPARATION, LevelScheme.CEFR),
        ]

        out: list[Subject] = []
        for name, desired_slug, category, scheme in subjects:
            # Be resilient in environments where Subjects already exist by name but have a different slug.
            subj = Subject.objects.filter(slug=desired_slug).first()
            if not subj:
                subj = Subject.objects.filter(name=name).first()

            if not subj:
                slug_to_use = desired_slug
                if Subject.objects.filter(slug=slug_to_use).exists():
                    slug_to_use = f"{desired_slug}-demo"
                subj = Subject.objects.create(
                    name=name,
                    slug=slug_to_use,
                    category=category,
                    level_scheme=scheme,
                )
                out.append(subj)
                continue

            update_fields: list[str] = []
            if subj.category != category:
                subj.category = category
                update_fields.append("category")
            if subj.level_scheme != scheme:
                subj.level_scheme = scheme
                update_fields.append("level_scheme")

            # If we found by name, try to align slug to the desired one when safe.
            if subj.slug != desired_slug and not Subject.objects.filter(slug=desired_slug).exclude(pk=subj.pk).exists():
                subj.slug = desired_slug
                update_fields.append("slug")

            if update_fields:
                subj.save(update_fields=update_fields)
            out.append(subj)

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

        for order, code, label in [
            (1, "beginner", "Beginner"),
            (2, "intermediate", "Intermediate"),
            (3, "advanced", "Advanced"),
        ]:
            Level.objects.get_or_create(
                scheme=LevelScheme.GENERIC3,
                code=code,
                defaults={"label": label, "order": order},
            )

        return out

    def _demo_phone(self, suffix: int) -> str:
        return f"{DEMO_PHONE_PREFIX}{suffix:03d}"

    def _create_user(self, User, *, phone: str, password: str, first: str, last: str):
        user, _ = User.objects.get_or_create(phone=phone, defaults={"first_name": first, "last_name": last})
        updates = []
        if first and user.first_name != first:
            user.first_name = first
            updates.append("first_name")
        if last and user.last_name != last:
            user.last_name = last
            updates.append("last_name")
        user.set_password(password)
        updates.append("password")
        user.save(update_fields=updates)
        return user

    def _create_student_profile(self, *, user, idx: int):
        sp, _ = StudentProfile.objects.get_or_create(user=user)
        sp.first_name = sp.first_name or user.first_name
        sp.last_name = sp.last_name or user.last_name
        sp.timezone = sp.timezone or "Asia/Tashkent"
        sp.status = "active"
        sp.level = sp.level or "intermediate"
        if not sp.subject_slugs:
            sp.subject_slugs = ["english"]
        if not sp.avatar_url:
            sp.avatar_url = f"https://cdn.example.com/avatars/student-{idx:03d}.jpg"
        sp.save()
        return sp

    def _create_tutor_profile(self, *, user, spec: DemoTutorSpec, idx: int) -> TutorProfile:
        tp, _ = TutorProfile.objects.update_or_create(
            user=user,
            defaults={
                "first_name": spec.first_name,
                "last_name": spec.last_name,
                "headline": spec.headline,
                "bio": spec.bio,
                "location_city": spec.city,
                "location_country": spec.country,
                "experience_years": spec.experience_years,
                "languages": spec.languages,
                "languages_prof": {spec.languages[0]: "native", (spec.languages[1] if len(spec.languages) > 1 else "en"): "advanced"},
                "exam_tags": spec.exam_tags,
                "timezone": "Asia/Tashkent",
                "status": "approved",
                "kyc_status": "verified",
                "education": "Toshkent universitetida bakalavr darajasi.",
                "experience_details": (
                    "5+ yil davomida o‘qituvchilik tajribasi. Darslar strukturali, amaliyotga boy va feedback bilan. "
                    "Har hafta progress va reja yangilanadi."
                ),
                "education_items": [
                    {
                        "degree": "Bakalavr",
                        "orgName": "Toshkent Universiteti",
                        "period": {"fromYear": 2016, "toYear": 2020},
                        "verification": "verified",
                    }
                ],
            },
        )

        # Do not overwrite manually customized tutor avatar on reseed.
        # Only backfill default avatar values when missing.
        avatar_updates: list[str] = []
        if not tp.avatar_asset_id:
            tp.avatar_asset_id = f"seed-avatar-{idx:02d}"
            avatar_updates.append("avatar_asset_id")
        if not tp.avatar_url:
            tp.avatar_url = DEFAULT_AVATAR_URL
            avatar_updates.append("avatar_url")
        if avatar_updates:
            tp.save(update_fields=avatar_updates + ["updated_at"])

        video, _ = TutorVideoIntro.objects.get_or_create(tutor=tp)
        video.status = "ready"
        video.asset_id = video.asset_id or f"seed-video-{idx:02d}"
        video.url = video.url or f"https://cdn.example.com/videos/tutor-{idx:02d}-intro.mp4"
        video.thumb_url = video.thumb_url or f"https://cdn.example.com/videos/tutor-{idx:02d}-intro.jpg"
        video.duration_sec = video.duration_sec or 75
        video.save()

        if tp.qual_docs.count() < 2:
            TutorQualification.objects.get_or_create(
                tutor=tp,
                asset_id=f"seed-cert-{idx:02d}-1",
                defaults={
                    "name": "Certificate of Teaching",
                    "file_url": "https://cdn.example.com/certs/cert-1.pdf",
                    "type": "certificate",
                    "size": 123456,
                    "issuer": "Cambridge",
                    "year": 2021,
                },
            )
            TutorQualification.objects.get_or_create(
                tutor=tp,
                asset_id=f"seed-cert-{idx:02d}-2",
                defaults={
                    "name": "Advanced Methodology",
                    "file_url": "https://cdn.example.com/certs/cert-2.pdf",
                    "type": "certificate",
                    "size": 223456,
                    "issuer": "British Council",
                    "year": 2022,
                },
            )

        TutorResource.objects.get_or_create(
            tutor=tp,
            title="Starter Pack (PDF)",
            defaults={
                "description": "Demo materials for students.",
                "type": "pdf",
                "file_url": "https://cdn.example.com/res/starter-pack.pdf",
                "size": 524288,
                "is_public": True,
            },
        )
        TutorResource.objects.get_or_create(
            tutor=tp,
            title="Intro Lesson (Video)",
            defaults={
                "description": "Short intro video for demo.",
                "type": "video",
                "file_url": "https://cdn.example.com/res/intro-lesson.m3u8",
                "size": 0,
                "is_public": True,
            },
        )

        return tp

    def _create_course(self, *, tp: TutorProfile, subject: Subject, idx: int, j: int) -> GroupCourse:
        is_individual = (j % 2 == 0)
        course_type = GroupCourse.CourseType.INDIVIDUAL if is_individual else GroupCourse.CourseType.GROUP

        now = timezone.now()
        start_date = (now - timezone.timedelta(days=14)).date()

        title = f"{subject.name} — {'1:1' if is_individual else 'Group'} course #{j + 1}"
        monthly_price = 180_000 + (idx * 10_000) + (j * 15_000)

        course = GroupCourse.objects.create(
            tutor=tp,
            course_type=course_type,
            title=title,
            description="Demo course description with a clear program, weekly plan and homework.",
            subject=subject,
            levels=["A2", "B1"] if subject.level_scheme == LevelScheme.CEFR else ["beginner", "intermediate"],
            duration_months=GroupCourse.DurationMonths.THREE,
            lessons_per_week=2,
            lesson_duration_minutes=60,
            max_students=1 if is_individual else 8,
            min_students=1 if is_individual else 2,
            monthly_price_uzs=monthly_price,
            enrollment_start=now - timezone.timedelta(days=7),
            enrollment_end=now + timezone.timedelta(days=7),
            start_date=start_date,
            status=GroupCourse.Status.DRAFT,
            cover_image_url=f"https://cdn.example.com/course-covers/{subject.slug}-{idx:02d}-{j + 1}.jpg",
        )

        schedule_pairs = [(0, time(18, 0)), (2, time(18, 0))]
        if (idx + j) % 2 == 1:
            schedule_pairs = [(1, time(19, 0)), (3, time(19, 0))]

        CourseSchedule.objects.bulk_create(
            [CourseSchedule(course=course, weekday=wd, start_time=t) for wd, t in schedule_pairs],
            ignore_conflicts=True,
        )

        CourseSessionGenerator(course).generate_all_sessions()

        course.status = GroupCourse.Status.IN_PROGRESS
        course.save(update_fields=["status", "updated_at"])

        return course

    def _activate_subscription_and_seed_attendance(self, *, course: GroupCourse, student, mark_past_completed: bool = True):
        subscription = SubscriptionService.create_subscription(course=course, student=student, start_date=course.start_date)

        first_payment = subscription.payments.order_by("period_start").first()
        if first_payment:
            first_payment.status = "paid"
            first_payment.paid_at = timezone.now()
            first_payment.save(update_fields=["status", "paid_at"])

        SubscriptionService.activate_subscription(subscription)

        if not mark_past_completed:
            return subscription

        now = timezone.now()
        past_sessions = list(course.sessions.filter(start_at__lt=now).order_by("start_at")[:4])
        if past_sessions:
            CourseSession.objects.filter(id__in=[s.id for s in past_sessions]).update(
                status=CourseSession.Status.COMPLETED,
                recording_url="https://cdn.example.com/recordings/demo-session.mp4",
            )

        for s in past_sessions:
            sp, _ = SessionParticipant.objects.get_or_create(session=s, subscription=subscription)
            if (s.session_number + int(student.id)) % 5 == 0:
                sp.status = SessionParticipant.Status.ABSENT
                sp.joined_at = None
                sp.left_at = None
                sp.total_duration_seconds = 0
            else:
                sp.status = SessionParticipant.Status.ATTENDED
                sp.joined_at = s.start_at + timezone.timedelta(minutes=2)
                sp.left_at = s.end_at - timezone.timedelta(minutes=3)
                sp.total_duration_seconds = max(0, int((sp.left_at - sp.joined_at).total_seconds()))
            sp.save(update_fields=["status", "joined_at", "left_at", "total_duration_seconds", "updated_at"])

        return subscription

    def _seed_bookings_and_reviews(self, *, tutor_user, students: list, tp: TutorProfile, idx: int):
        now = timezone.now().replace(microsecond=0)

        comments = [
            "Ajoyib tushuntiradi. Juda foydali dars bo‘ldi!",
            "Reja aniq, uy vazifalar yaxshi tanlangan.",
            "Speaking bo‘yicha zo‘r feedback berdi.",
            "Masalalarni sodda qilib tushuntirib berdi.",
            "Muloqot oson, darslar qiziqarli o‘tadi.",
        ]
        ratings = [5, 5, 4, 5, 4]

        created_bookings: list[Booking] = []
        for i in range(10):
            student = students[(idx * 3 + i) % len(students)]
            start = now - timezone.timedelta(days=20 - i)
            end = start + timezone.timedelta(minutes=60)
            b = Booking.objects.create(
                tutor=tutor_user,
                student=student,
                subject_name="Demo",
                subject_slug="english",
                offer_id=None,
                start_at=start,
                end_at=end,
                duration_min=60,
                price_minor_uzs=120_000 + (idx * 5_000),
                currency="UZS",
                status=Booking.Status.COMPLETED,
            )
            created_bookings.append(b)

            conv, _ = Conversation.objects.get_or_create(tutor=tutor_user, student=student)
            Message.objects.get_or_create(conversation=conv, sender=student, body="Salom! Darsga tayyorman.")
            Message.objects.get_or_create(conversation=conv, sender=tutor_user, body="Zo‘r, boshlaymiz. Bugun rejamiz tayyor.")

        review_bookings = created_bookings[:3]
        for k, b in enumerate(review_bookings):
            student = b.student
            r = Review.objects.create(
                booking=b,
                tutor=tutor_user,
                student=student,
                rating=ratings[(idx + k) % len(ratings)],
                comment=comments[(idx + k) % len(comments)],
                created_at=(now - timezone.timedelta(days=14 - k)),
            )
            r.reply_text = "Rahmat! Keyingi darsda yanada kuchli qilamiz."
            r.reply_at = r.created_at + timezone.timedelta(days=1)
            r.save(update_fields=["reply_text", "reply_at"])

            voters = [s for s in students if s.id != student.id][:3]
            for voter in voters:
                ReviewHelpful.objects.get_or_create(review=r, user=voter)

        qs_book = Booking.objects.filter(tutor=tutor_user, status__in=[Booking.Status.COMPLETED, Booking.Status.CONFIRMED])
        tp.lessons_count = qs_book.count()
        tp.students_count = qs_book.values("student_id").distinct().count()
        tp.save(update_fields=["lessons_count", "students_count", "updated_at"])

        cache.delete(f"tutor_profile:{tutor_user.id}")
        cache.delete(f"reviews_summary:{tutor_user.id}")

    def _purge(self, *, User, demo_users):
        uids = [u.id for u in demo_users]

        Booking.objects.filter(student_id__in=uids).delete()
        Booking.objects.filter(tutor_id__in=uids).delete()

        Conversation.objects.filter(student_id__in=uids).delete()
        Conversation.objects.filter(tutor_id__in=uids).delete()

        CourseSubscription.objects.filter(student_id__in=uids).delete()

        TutorProfile.objects.filter(user_id__in=uids).delete()
        StudentProfile.objects.filter(user_id__in=uids).delete()

        # Invalidate promotions cache keys (best-effort)
        for limit in (5, 6, 10, 12, 20):
            cache.delete(f"promotions:homepage_carousel:{limit}")

    def _seed_promotions(self, *, tutor_profiles: list[TutorProfile]):
        # Public endpoint requires:
        # PromoCampaign ACTIVE + PAID + active time window + creative ACTIVE + placement
        now = timezone.now()
        starts_at = now - timezone.timedelta(days=1)
        ends_at = now + timezone.timedelta(days=30)

        items_count = min(5, len(tutor_profiles))
        for i in range(items_count):
            tp = tutor_profiles[i]
            image_url = f"https://cdn.example.com/promotions/homepage-{i + 1}.jpg"
            subject_slug = "english" if i % 2 == 0 else "mathematics"
            titles = {
                "uz": f"Top tutor: {tp.first_name} {tp.last_name}",
                "ru": f"Top tutor: {tp.first_name} {tp.last_name}",
                "en": f"Top tutor: {tp.first_name} {tp.last_name}",
            }
            subtitles = {
                "uz": "Chegirma va maxsus dars rejalari",
                "ru": "Скидки и специальные планы уроков",
                "en": "Discounts and special lesson plans",
            }

            creative = PromoCreative.objects.filter(
                placement=PromoCreative.Placement.HOMEPAGE_CAROUSEL,
                tutor=tp,
                image_url=image_url,
            ).first()
            if not creative:
                creative = PromoCreative.objects.create(
                    placement=PromoCreative.Placement.HOMEPAGE_CAROUSEL,
                    tutor=tp,
                    image_url=image_url,
                    titles=titles,
                    subtitles=subtitles,
                    audience_type=PromoCreative.AudienceType.GENERAL,
                    subject_slug=subject_slug,
                    status=PromoCreative.Status.ACTIVE,
                )
            else:
                update_fields: list[str] = []
                if creative.titles != titles:
                    creative.titles = titles
                    update_fields.append("titles")
                if creative.subtitles != subtitles:
                    creative.subtitles = subtitles
                    update_fields.append("subtitles")
                if creative.subject_slug != subject_slug:
                    creative.subject_slug = subject_slug
                    update_fields.append("subject_slug")
                if creative.status != PromoCreative.Status.ACTIVE:
                    creative.status = PromoCreative.Status.ACTIVE
                    update_fields.append("status")
                if update_fields:
                    creative.save(update_fields=update_fields)

            campaign = PromoCampaign.objects.filter(creative=creative, owner_tutor=tp).order_by("-starts_at").first()
            if not campaign:
                PromoCampaign.objects.create(
                    creative=creative,
                    package=None,
                    owner_tutor=tp,
                    starts_at=starts_at,
                    ends_at=ends_at,
                    priority=90 - i,
                    status=PromoCampaign.Status.ACTIVE,
                    payment_status=PromoCampaign.PaymentStatus.PAID,
                    amount_minor_uzs=0,
                    currency="UZS",
                )
            else:
                campaign.starts_at = starts_at
                campaign.ends_at = ends_at
                campaign.priority = 90 - i
                campaign.status = PromoCampaign.Status.ACTIVE
                campaign.payment_status = PromoCampaign.PaymentStatus.PAID
                campaign.save(update_fields=["starts_at", "ends_at", "priority", "status", "payment_status", "updated_at"])

        # Invalidate promotions cache keys (best-effort)
        for limit in (5, 6, 10, 12, 20):
            cache.delete(f"promotions:homepage_carousel:{limit}")

    @transaction.atomic
    def handle(self, *args, **opts):
        User = get_user_model()

        tutors_count = max(1, int(opts.get("tutors") or 12))
        courses_per_tutor = max(1, int(opts.get("courses_per_tutor") or 4))
        students_count = max(1, int(opts.get("students") or 36))
        password = str(opts.get("password") or "Passw0rd!")
        reset = bool(opts.get("reset"))

        subjects = self._ensure_catalog()
        if not subjects:
            raise RuntimeError("No subjects available to seed demo courses")

        tutor_phones = [self._demo_phone(i) for i in range(1, tutors_count + 1)]
        student_phones = [self._demo_phone(100 + i) for i in range(1, students_count + 1)]

        demo_users = list(User.objects.filter(phone__in=(tutor_phones + student_phones)))
        if reset and demo_users:
            self.stdout.write("Reset enabled: purging existing demo data for demo phones...")
            self._purge(User=User, demo_users=demo_users)

        students = []
        for i, phone in enumerate(student_phones, start=1):
            u = self._create_user(User, phone=phone, password=password, first=f"Student{i}", last="Demo")
            self._create_student_profile(user=u, idx=i)
            students.append(u)

        created_courses: list[GroupCourse] = []
        created_tutor_profiles: list[TutorProfile] = []
        created_subs = 0

        for i, phone in enumerate(tutor_phones, start=1):
            spec = TUTOR_SPECS[(i - 1) % len(TUTOR_SPECS)]
            tutor_user = self._create_user(User, phone=phone, password=password, first=spec.first_name, last=spec.last_name)
            tp = self._create_tutor_profile(user=tutor_user, spec=spec, idx=i)
            created_tutor_profiles.append(tp)

            for j in range(courses_per_tutor):
                subj = subjects[(i + j) % len(subjects)]
                course = self._create_course(tp=tp, subject=subj, idx=i, j=j)
                created_courses.append(course)

                if course.course_type == GroupCourse.CourseType.INDIVIDUAL:
                    student = students[(i * 7 + j) % len(students)]
                    self._activate_subscription_and_seed_attendance(course=course, student=student)
                    created_subs += 1
                else:
                    cohort = []
                    for k in range(5):
                        cohort.append(students[(i * 5 + j * 11 + k) % len(students)])
                    for st in cohort:
                        self._activate_subscription_and_seed_attendance(course=course, student=st)
                        created_subs += 1

            self._seed_bookings_and_reviews(tutor_user=tutor_user, students=students, tp=tp, idx=i)

        # Promotions (public carousel)
        self._seed_promotions(tutor_profiles=created_tutor_profiles)

        tutors_qs = TutorProfile.objects.filter(user__phone__startswith=DEMO_PHONE_PREFIX)
        avg_rating = Review.objects.filter(tutor__phone__startswith=DEMO_PHONE_PREFIX).aggregate(a=Avg("rating")).get("a")
        reviews_total = Review.objects.filter(tutor__phone__startswith=DEMO_PHONE_PREFIX).aggregate(c=Count("id")).get("c")

        self.stdout.write(
            self.style.SUCCESS(
                "Seeded full demo successfully: "
                f"tutors={tutors_qs.count()}, courses={len(created_courses)}, subscriptions={created_subs}, "
                f"reviews={reviews_total or 0}, avgReviewRating={round(float(avg_rating or 0), 2)}"
            )
        )
