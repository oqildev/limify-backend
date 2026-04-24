from django.db.models import Q
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser
from rest_framework import status
from core.response import list_response
from .models import TutorProfile
from django.utils import timezone
from drf_spectacular.utils import extend_schema, OpenApiResponse
from drf_spectacular.types import OpenApiTypes
from rest_framework import serializers


class AdminTutorApproveIn(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True)


class AdminTutorRejectIn(serializers.Serializer):
    reason = serializers.CharField()


@extend_schema(
    responses={200: OpenApiTypes.OBJECT},
    description="GET /api/v1/admin/tutors/reviews?status=under_review|approved|rejected&query=ali",
)
class AdminTutorReviewListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        status_q = request.GET.get("status", "under_review")
        q = request.GET.get("query", "")
        qs = TutorProfile.objects.filter(status=status_q)
        if q:
            qs = qs.filter(
                Q(first_name__icontains=q) |
                Q(last_name__icontains=q) |
                Q(email__icontains=q) |
                Q(user__phone__icontains=q)
            )
        data = [{
            "id": tp.id,
            "userId": tp.user_id,
            "fullName": f"{tp.first_name} {tp.last_name}".strip(),
            "email": tp.email or tp.user.email,
            "phone": tp.user.phone,
            "status": tp.status,
            "createdAt": tp.created_at.isoformat(),
        } for tp in qs.order_by("-created_at")[:200]]
        return list_response(items=data)


@extend_schema(responses={200: OpenApiTypes.OBJECT})
class AdminTutorApproveView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(request=AdminTutorApproveIn, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, tutor_id: int):
    # request/response shapes are simple objects, annotate for schema clarity
    # (body: {"note": "optional"})
        try:
            tp = TutorProfile.objects.get(id=tutor_id)
        except TutorProfile.DoesNotExist:
            return Response({"detail": "Tutor not found"}, status=404)

        if tp.status == "approved":
            return Response({"ok": True, "status": "approved"})

        if not tp.is_basic_complete() or not tp.is_qualification_complete():
            return Response(
                {"detail": "Profile incomplete", "code": "TUTOR_INCOMPLETE_PROFILE"},
                status=422,
            )

        tp.status = "approved"
        tp.reject_reason = ""
        tp.save(update_fields=["status", "reject_reason"])
        # TODO: notifications.notify_user(tp.user_id, "Tutor profile approved")
        return Response({"ok": True, "status": "approved"})


@extend_schema(responses={200: OpenApiTypes.OBJECT})
class AdminTutorRejectView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(request=AdminTutorRejectIn, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, tutor_id: int):
        reason = (request.data or {}).get("reason", "").strip()
        if not reason:
            return Response({"detail": "Reason required"}, status=400)
        try:
            tp = TutorProfile.objects.get(id=tutor_id)
        except TutorProfile.DoesNotExist:
            return Response({"detail": "Tutor not found"}, status=404)

        tp.status = "rejected"
        tp.reject_reason = reason[:2000]
        tp.save(update_fields=["status", "reject_reason"])
        # TODO: notifications.notify_user(tp.user_id, f"Rejected: {reason}")
        return Response({"ok": True, "status": "rejected"})
