"""Onboarding status helpers.

Return a lightweight state machine describing where the user is in
student or tutor onboarding so frontend can route correctly.
"""
from django.contrib.auth import get_user_model
from students.models import StudentProfile
from tutors.models import TutorProfile

User = get_user_model()

"""
Simplified step definitions:
 - Student: account -> learning_profile -> (dashboard)
 - Tutor: account -> profile_basic -> qualification -> review/approval (no explicit submit step)

Removed legacy terminal steps 'complete' (student) and 'submit' (tutor). The
frontend now receives dashboard navigation targets directly after the preceding
data-collection step succeeds.
"""

STUDENT_STEPS = ["account", "learning_profile"]
TUTOR_STEPS = ["account", "profile_basic", "qualification", "review"]


def student_state(user):
    try:
        sp: StudentProfile = user.student_profile  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return {"role": "student", "next": "learning_profile", "completed": False, "steps": STUDENT_STEPS}
    if sp.status == "active":
        # Fully onboarded
        return {"role": "student", "next": "student-dashboard", "completed": True, "steps": STUDENT_STEPS}
    if not (sp.goals or sp.level or sp.subject_slugs):
        return {"role": "student", "next": "learning_profile", "completed": False, "steps": STUDENT_STEPS}
    # After learning profile filled we directly mark active elsewhere and send dashboard
    return {"role": "student", "next": "student-dashboard", "completed": True, "steps": STUDENT_STEPS}


def tutor_state(user):
    try:
        tp: TutorProfile = user.tutor_profile  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return {"role": "tutor", "next": "profile_basic", "completed": False, "steps": TUTOR_STEPS}
    if tp.status == "rejected":
        return {
            "role": "tutor",
            "next": "profile_basic",
            "completed": False,
            "steps": TUTOR_STEPS,
            "rejectionReason": tp.reject_reason or "",
        }
    if tp.status == "approved":
        return {"role": "tutor", "next": "teacher-dashboard", "completed": True, "steps": TUTOR_STEPS}
    if tp.status == "under_review":
        # still waiting for manual approval
        return {"role": "tutor", "next": "review", "completed": False, "steps": TUTOR_STEPS}
    if not tp.is_basic_complete():
        return {"role": "tutor", "next": "profile_basic", "completed": False, "steps": TUTOR_STEPS}
    if not tp.is_qualification_complete():
        return {"role": "tutor", "next": "qualification", "completed": False, "steps": TUTOR_STEPS}
    # All information provided. Only "approved" means fully completed. Otherwise stay in review state.
    if tp.status == "approved":
        return {"role": "tutor", "next": "teacher-dashboard", "completed": True, "steps": TUTOR_STEPS}
    # draft (should have been auto-submitted by qualification view) OR under_review OR rejected (after rework)
    return {"role": "tutor", "next": "review", "completed": False, "steps": TUTOR_STEPS}


def resolve_onboarding(user):
    if hasattr(user, "tutor_profile"):
        return tutor_state(user)
    if hasattr(user, "student_profile"):
        return student_state(user)
    return None


def steps_catalog():
    return {"student": STUDENT_STEPS, "tutor": TUTOR_STEPS}
