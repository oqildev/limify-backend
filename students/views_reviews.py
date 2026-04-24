from __future__ import annotations

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.pagination import PageNumberPagination

from dashboard.permissions import IsStudent
from students.serializers_reviews import StudentPendingReviewItemSerializer, StudentReviewListItemSerializer
from reviews.services import get_student_pending_sessions_queryset, get_student_reviews_queryset


class CountResultsOnlyPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_paginated_response(self, data):
        return Response({"count": self.page.paginator.count, "results": data})


class StudentMeReviewsView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        pending_only = str(request.query_params.get("pendingOnly", "")).lower() in {"true", "1", "yes"}
        q = (request.query_params.get("q") or "").strip() or None
        rating = request.query_params.get("rating")
        ordering = (request.query_params.get("ordering") or "-created_at").strip()
        try:
            rating_int = int(rating) if rating not in (None, "") else None
        except Exception:
            rating_int = None

        paginator = CountResultsOnlyPagination()

        if pending_only:
            qs = get_student_pending_sessions_queryset(student_id=request.user.id)
            page = paginator.paginate_queryset(qs, request, view=self)
            data = StudentPendingReviewItemSerializer(page, many=True).data
            return paginator.get_paginated_response(data)

        qs = get_student_reviews_queryset(student_id=request.user.id, q=q, rating=rating_int, ordering=ordering)
        page = paginator.paginate_queryset(qs, request, view=self)
        data = StudentReviewListItemSerializer(page, many=True).data
        return paginator.get_paginated_response(data)
