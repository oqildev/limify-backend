from django.test import TestCase
from django.contrib.auth import get_user_model
from core.onboarding import student_state, tutor_state, resolve_onboarding, steps_catalog
from students.models import StudentProfile
from tutors.models import TutorProfile

User = get_user_model()

class OnboardingStateTests(TestCase):
    def test_student_flow_basic(self):
        u = User.objects.create_user(phone="+998901234567")
        # no profile yet
        st = student_state(u)
        self.assertEqual(st["next"], "learning_profile")
        sp = StudentProfile.objects.create(user=u)
        sp.goals = "Improve English"
        sp.save()
        # After goals filled we now directly consider dashboard (activation handled in view)
        sp.status = "active"  # simulate activation in view layer
        sp.save()
        st2 = student_state(u)
        self.assertEqual(st2["next"], "student-dashboard")
        self.assertTrue(st2["completed"])  # dashboard

    def test_tutor_rejected(self):
        u = User.objects.create_user(phone="+998901111111")
        tp = TutorProfile.objects.create(user=u, status="rejected", reject_reason="Docs invalid")
        st = tutor_state(u)
        self.assertIn("rejectionReason", st)
        self.assertEqual(st["next"], "profile_basic")

    def test_steps_catalog(self):
        catalog = steps_catalog()
        self.assertIn("student", catalog)
        self.assertIn("tutor", catalog)

    def test_resolve_prefers_tutor(self):
        u = User.objects.create_user(phone="+998901222222")
        TutorProfile.objects.create(user=u)
        StudentProfile.objects.create(user=u)
        st = resolve_onboarding(u)
        self.assertEqual(st["role"], "tutor")
