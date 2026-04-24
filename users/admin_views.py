from __future__ import annotations

from django.db import IntegrityError
from django.db.models import Q
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from authapp.models import AuditLog
from core.problem import problem
from core.response import paginated_response, item_response
from users.models import User


def _parse_int(value, *, default: int, min_value: int | None = None, max_value: int | None = None) -> int:
    try:
        v = int(value)
    except Exception:
        v = default
    if min_value is not None:
        v = max(min_value, v)
    if max_value is not None:
        v = min(max_value, v)
    return v


def _user_role(user: User) -> str:
    # Prefer tutor if both profiles exist for any reason
    if hasattr(user, "tutor_profile") and user.tutor_profile is not None:
        return "tutor"
    if hasattr(user, "student_profile") and user.student_profile is not None:
        return "student"
    return "user"


def _user_full_name(user: User) -> str:
    first = (user.first_name or "").strip()
    last = (user.last_name or "").strip()

    # Fallback to profile names if User name is empty
    if not (first or last):
        tp = getattr(user, "tutor_profile", None)
        if tp is not None:
            first = (tp.first_name or "").strip()
            last = (tp.last_name or "").strip()
    if not (first or last):
        sp = getattr(user, "student_profile", None)
        if sp is not None:
            first = (sp.first_name or "").strip()
            last = (sp.last_name or "").strip()

    full = f"{first} {last}".strip()
    return full or user.phone


class AdminUserListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        query = (request.query_params.get("query") or "").strip()
        role = (request.query_params.get("role") or "").strip().lower()  # student|tutor
        status_q = (request.query_params.get("status") or "").strip().lower()  # active|blocked

        limit = _parse_int(request.query_params.get("limit"), default=20, min_value=1, max_value=100)
        offset = _parse_int(request.query_params.get("offset"), default=0, min_value=0)

        qs = User.objects.all()

        if role == "tutor":
            qs = qs.filter(tutor_profile__isnull=False)
        elif role == "student":
            qs = qs.filter(student_profile__isnull=False)
        elif role:
            return problem(400, "VALIDATION_ERROR", "invalid role", request=request)

        if status_q == "active":
            qs = qs.filter(is_active=True)
        elif status_q == "blocked":
            qs = qs.filter(is_active=False)
        elif status_q:
            return problem(400, "VALIDATION_ERROR", "invalid status", request=request)

        if query:
            qs = qs.filter(
                Q(phone__icontains=query)
                | Q(email__icontains=query)
                | Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
                | Q(tutor_profile__first_name__icontains=query)
                | Q(tutor_profile__last_name__icontains=query)
                | Q(tutor_profile__email__icontains=query)
                | Q(student_profile__first_name__icontains=query)
                | Q(student_profile__last_name__icontains=query)
            )

        qs = qs.order_by("-date_joined")
        total = qs.count()

        users = list(qs.prefetch_related("tutor_profile", "student_profile")[offset : offset + limit])
        items = [
            {
                "id": u.id,
                "fullName": _user_full_name(u),
                "phone": u.phone,
                "role": _user_role(u),
                "status": "active" if u.is_active else "blocked",
                "createdAt": u.date_joined.date().isoformat(),
            }
            for u in users
        ]

        has_more = offset + limit < total
        return paginated_response(
            items,
            total=total,
            limit=limit,
            offset=offset,
            has_more=has_more,
        )


class AdminUserDetailView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request, id: int):
        obj = get_object_or_404(User.objects.prefetch_related("tutor_profile", "student_profile"), id=id)
        data = {
            "id": obj.id,
            "phone": obj.phone,
            "email": obj.email,
            "firstName": obj.first_name,
            "lastName": obj.last_name,
            "fullName": _user_full_name(obj),
            "role": _user_role(obj),
            "isActive": obj.is_active,
            "isStaff": obj.is_staff,
            "createdAt": obj.date_joined.isoformat(),
        }
        return item_response(data)

    @transaction.atomic
    def patch(self, request, id: int):
        obj = get_object_or_404(User, id=id)
        updates: dict[str, object] = {}

        if "firstName" in request.data:
            updates["first_name"] = (request.data.get("firstName") or "").strip()[:60]
        if "lastName" in request.data:
            updates["last_name"] = (request.data.get("lastName") or "").strip()[:60]
        if "email" in request.data:
            updates["email"] = (request.data.get("email") or "").strip() or None
        if "isActive" in request.data:
            updates["is_active"] = bool(request.data.get("isActive"))

        # Do not allow changing phone/permissions via this endpoint.
        if not updates:
            return problem(400, "VALIDATION_ERROR", "no fields to update", request=request)

        for k, v in updates.items():
            setattr(obj, k, v)

        try:
            obj.save(update_fields=list(updates.keys()))
        except IntegrityError:
            # Most likely email uniqueness (case-insensitive) conflict
            return problem(409, "VALIDATION_ERROR", "email already taken", request=request)

        AuditLog.write(
            "admin.user.update",
            user=request.user,
            entity="user",
            entity_id=str(obj.id),
            meta={"updates": updates},
        )
        return Response({"ok": True})

    @transaction.atomic
    def delete(self, request, id: int):
        """Soft-delete semantics: mark user inactive.

        Hard delete is dangerous due to FK relations (tutor/student profiles, bookings, payments, etc.).
        """
        obj = get_object_or_404(User, id=id)
        if obj.is_active:
            obj.is_active = False
            obj.save(update_fields=["is_active"])
        AuditLog.write("admin.user.delete", user=request.user, entity="user", entity_id=str(obj.id))
        return Response(status=204)
