from rest_framework.permissions import BasePermission


class IsStudent(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not (user and user.is_authenticated):
            return False
        # Accept if explicit role or student profile exists
        if getattr(user, "role", None) == "student":
            return True
        try:
            # OneToOne reverse raises AttributeError subclass if missing
            return hasattr(user, "student_profile") and user.student_profile is not None
        except Exception:
            return False


class IsTutor(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not (user and user.is_authenticated):
            return False
        if getattr(user, "role", None) == "tutor":
            return True
        try:
            return hasattr(user, "tutor_profile") and user.tutor_profile is not None
        except Exception:
            return False
