from __future__ import annotations
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.core.cache import cache

from tutors.models import TutorProfile, TutorVideoIntro, TutorQualification, TutorResource
from catalog.models import Subject
from courses.models import CourseSession, CourseSubscription, GroupCourse, SessionParticipant
from reviews.models import Review, ReviewHelpful, ReviewReply

User = get_user_model()


class Command(BaseCommand):
    help = "Seed Tutor (+998900000001) public profile data, resources, course sessions, attendance, and reviews for demo"

    def add_arguments(self, parser):
        parser.add_argument("--tutor-phone", default="+998900000001")
        parser.add_argument("--password", default="coder777999")
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete previously seeded 'Seed Review — ...' courses (and cascaded sessions/participants/reviews) for this tutor",
        )

    def handle(self, *args, **options):
        with transaction.atomic():
            # Ensure Tutor account exists with the given phone, set password if needed
            tutor_phone = options.get("tutor_phone") or "+998900000001"
            tutor_password = options.get("password") or "coder777999"
            tutor_user, created = User.objects.get_or_create(
                phone=tutor_phone,
                defaults={
                    "first_name": "Aziza",
                    "last_name": "Fozilova",
                    # other defaults can be added if your User model requires
                },
            )
            # Set password to the provided value (force-reset for demo convenience)
            tutor_user.set_password(tutor_password)
            tutor_user.save(update_fields=["password"])

            # Ensure a TutorProfile exists for this user
            try:
                tp = TutorProfile.objects.select_for_update().get(user=tutor_user)
            except TutorProfile.DoesNotExist:
                tp = TutorProfile.objects.create(user=tutor_user)
            # Basic profile enrichments
            tutor_user.first_name = tutor_user.first_name or "Tutor"
            tutor_user.last_name = tutor_user.last_name or "Demo"
            tutor_user.save(update_fields=["first_name", "last_name"])  # keep names in User too

            tp.first_name = tp.first_name or "Tutor"
            tp.last_name = tp.last_name or "Demo"
            tp.headline = tp.headline or "Certified English tutor"
            tp.bio = tp.bio or (
                "Men ingliz tilini 5+ yil davomida o'rgataman. "
                "IELTS tayyorlov, umumiy ingliz va suhbat amaliyoti bo'yicha yordam beraman."
            )
            tp.location_city = "Toshkent"
            tp.location_country = "O‘zbekiston"
            # Experience bucket closest to 5 years
            tp.experience_years = tp.experience_years or "3-5"
            # Languages and proficiency
            langs = set(tp.languages or []) | {"uz", "en"}
            tp.languages = sorted(langs)
            prof = dict(tp.languages_prof or {})
            prof.setdefault("uz", "native")
            prof.setdefault("en", "advanced")
            tp.languages_prof = prof
            # Exam prep tag
            tags = set(tp.exam_tags or []) | {"IELTS"}
            tp.exam_tags = sorted(tags)
            # Education items
            tp.education_items = [
                {
                    "degree": "Bakalavr — Ingliz filologiyasi",
                    "orgName": "Toshkent Davlat Universiteti",
                    "period": {"fromYear": 2016, "toYear": 2020},
                    "verification": "verified",
                }
            ]
            tp.status = tp.status if tp.status in {"approved", "under_review"} else "approved"
            tp.kyc_status = "verified"
            tp.save()

            # Video intro thumb
            video, _ = TutorVideoIntro.objects.get_or_create(tutor=tp)
            if video.status == "empty":
                video.status = "ready"
                video.url = video.url or "https://cdn.example.com/videos/demo-intro.mp4"
                video.duration_sec = video.duration_sec or 90
            video.thumb_url = "https://cdn.example.com/videos/demo-intro.jpg"
            video.save()

            # Qualification: ensure at least one with issuer/year
            if not tp.qual_docs.exists():
                TutorQualification.objects.create(
                    tutor=tp,
                    asset_id="seed-tesol",
                    name="TESOL Certificate",
                    file_url="https://cdn.example.com/certs/tesol.pdf",
                    type="certificate",
                    size=123456,
                    issuer="Cambridge",
                    year=2021,
                )
            else:
                q = tp.qual_docs.first()
                if not q.issuer:
                    q.issuer = "Cambridge"
                if not q.year:
                    q.year = 2021
                q.save(update_fields=["issuer", "year"])

            # Public resources preview
            if not tp.resources.filter(title="General English Starter Pack").exists():
                TutorResource.objects.create(
                    tutor=tp,
                    title="General English Starter Pack",
                    type="pdf",
                    size=524288,
                    file_url="https://cdn.example.com/res/ge-starter.pdf",
                    is_public=True,
                )
            if not tp.resources.filter(title="IELTS Speaking Sample").exists():
                TutorResource.objects.create(
                    tutor=tp,
                    title="IELTS Speaking Sample",
                    type="video",
                    size=0,
                    file_url="https://cdn.example.com/res/ielts-speaking.m3u8",
                    is_public=True,
                )

            # Students for demo reviews/bookings
            s1, _ = User.objects.get_or_create(phone="+998900000010", defaults={"first_name": "Malika", "last_name": "T."})
            s2, _ = User.objects.get_or_create(phone="+998900000011", defaults={"first_name": "Javohir", "last_name": "U."})
            # Set avatars if StudentProfile exists; otherwise keep for User if fields exist elsewhere
            from students.models import StudentProfile
            sp1, _ = StudentProfile.objects.get_or_create(user=s1)
            sp2, _ = StudentProfile.objects.get_or_create(user=s2)
            sp1.first_name = sp1.first_name or "Malika"
            sp1.last_name = sp1.last_name or "T."
            sp2.first_name = sp2.first_name or "Javohir"
            sp2.last_name = sp2.last_name or "U."
            # Add avatar_url attribute if present in model (fallback ignored if absent)
            if hasattr(sp1, "avatar_url"):
                sp1.avatar_url = "https://cdn.example.com/avatars/malika.jpg"
            if hasattr(sp2, "avatar_url"):
                sp2.avatar_url = "https://cdn.example.com/avatars/javohir.jpg"
            sp1.level = sp1.level or "beginner"
            sp2.level = sp2.level or "advanced"
            sp1.save()
            sp2.save()

            if bool(options.get("reset")):
                GroupCourse.objects.filter(tutor=tp, title__startswith="Seed Review — ").delete()

            now = timezone.now().replace(microsecond=0)

            subjects = [
                ("English", "english", 60),
                ("IELTS", "ielts", 90),
                ("Business English", "business-english", 90),
                ("Conversation", "conversation", 60),
            ]

            # Ensure subjects + courses exist
            courses: dict[str, GroupCourse] = {}
            for subj_name, subj_slug, dur_min in subjects:
                subj_obj, _ = Subject.objects.get_or_create(
                    slug=subj_slug,
                    defaults={"name": subj_name},
                )
                course = GroupCourse.objects.create(
                    tutor=tp,
                    course_type=GroupCourse.CourseType.GROUP,
                    title=f"Seed Review — {subj_name}",
                    description="Seeded for Reviews & Ratings demo",
                    subject=subj_obj,
                    duration_months=GroupCourse.DurationMonths.THREE,
                    lessons_per_week=2,
                    lesson_duration_minutes=dur_min,
                    max_students=10,
                    min_students=2,
                    monthly_price_uzs=200_000,
                    status=GroupCourse.Status.IN_PROGRESS,
                    is_listed=True,
                )
                courses[subj_slug] = course

            # Ensure subscriptions for both students for all seeded courses
            today = now.date()
            subs: dict[tuple[int, str], CourseSubscription] = {}
            for student in [s1, s2]:
                for subj_slug, course in courses.items():
                    sub = CourseSubscription.objects.create(
                        course=course,
                        student=student,
                        start_date=today,
                        end_date=today + timezone.timedelta(days=90),
                        current_period_start=today,
                        current_period_end=today + timezone.timedelta(days=30),
                        monthly_price_uzs=course.monthly_price_uzs,
                        status=CourseSubscription.Status.ACTIVE,
                    )
                    subs[(student.id, subj_slug)] = sub

            # Create sessions across ~6 months for trends, and attendance records
            participations: list[SessionParticipant] = []
            for month_back in range(0, 6):
                base = now - timezone.timedelta(days=30 * month_back)
                for j, (subj_name, subj_slug, dur_min) in enumerate(subjects):
                    course = courses[subj_slug]
                    start = base - timezone.timedelta(days=2 + j, hours=(j % 3) * 2)
                    end = start + timezone.timedelta(minutes=dur_min)
                    sess = CourseSession.objects.create(
                        course=course,
                        session_number=(month_back * 10) + j + 1,
                        start_at=start,
                        end_at=end,
                        status=CourseSession.Status.COMPLETED,
                        room_uuid=f"seed-{course.id}-{month_back}-{j}",
                    )
                    # alternate who attended
                    student = s1 if (j + month_back) % 2 == 0 else s2
                    sp = SessionParticipant.objects.create(
                        session=sess,
                        subscription=subs[(student.id, subj_slug)],
                        status=SessionParticipant.Status.ATTENDED,
                        joined_at=start,
                        left_at=end,
                        total_duration_seconds=max(0, int((end - start).total_seconds())),
                    )
                    participations.append(sp)

            # Create reviews for most bookings (some left without review to keep it realistic)
            comments = [
                "Ajoyib dars bo‘ldi. Juda foydali!",
                "Reja aniq va tushuntirishlari zo‘r.",
                "Speaking bo‘yicha kuchli feedback berdi.",
                "Ba’zi joylari qiyin bo‘ldi, lekin yaxshi tushuntirdi.",
                "Juda sabrli va professional. Tavsiya qilaman.",
            ]
            ratings = [5, 5, 4, 5, 4, 3]

            created_reviews: list[Review] = []
            for idx_sp, sp in enumerate(participations):
                # leave every 5th attended session without review
                if idx_sp % 5 == 0:
                    continue
                tutor_id = sp.session.course.tutor.user_id
                student_id = sp.subscription.student_id
                r = Review.objects.create(
                    session_participant=sp,
                    tutor_id=tutor_id,
                    student_id=student_id,
                    rating=ratings[idx_sp % len(ratings)],
                    comment=comments[idx_sp % len(comments)],
                )
                # Backdate created_at to spread across months (use session end)
                Review.objects.filter(id=r.id).update(created_at=sp.session.end_at + timezone.timedelta(hours=1))
                created_reviews.append(r)

            # Replies for ~60% of reviews + helpful votes
            extra1, _ = User.objects.get_or_create(phone="+998900000012", defaults={"first_name": "Demo", "last_name": "Voter1"})
            extra2, _ = User.objects.get_or_create(phone="+998900000013", defaults={"first_name": "Demo", "last_name": "Voter2"})
            voters = [s1, s2, extra1, extra2]

            for i, r in enumerate(created_reviews):
                # reply every ~3rd review
                if i % 3 != 0:
                    reply_text = "Rahmat! Keyingi darsda yanada yaxshi qilamiz."
                    rr = ReviewReply.objects.create(review=r, tutor=tutor_user, reply=reply_text)
                    ReviewReply.objects.filter(id=rr.id).update(created_at=r.created_at + timezone.timedelta(days=1))
                    r.reply_text = reply_text
                    r.reply_at = r.created_at + timezone.timedelta(days=1)
                    r.save(update_fields=["reply_text", "reply_at"])

                # 0-3 helpful votes
                for voter in voters[: (i % 4)]:
                    if voter.id != r.student_id:
                        ReviewHelpful.objects.get_or_create(review=r, user=voter)

            # Update denormalized counters quickly (simple counts)
            from django.db.models import Count, Avg
            tp.reviews_count = Review.objects.filter(tutor=tutor_user).count()
            agg = Review.objects.filter(tutor=tutor_user).aggregate(a=Avg("rating"))
            tp.rating = agg.get("a") or 0
            # Lessons and students via session attendance
            qs_att = SessionParticipant.objects.filter(
                session__course__tutor=tp,
                status=SessionParticipant.Status.ATTENDED,
            )
            tp.lessons_count = qs_att.count()
            tp.students_count = qs_att.values("subscription__student_id").distinct().count()
            tp.save(update_fields=["reviews_count", "rating", "lessons_count", "students_count"])

        # Invalidate caches after commit
        cache.delete(f"tutor_profile:{tutor_user.id}")
        cache.delete(f"reviews_summary:{tutor_user.id}")
        self.stdout.write(self.style.SUCCESS("Seeded tutor details successfully"))
