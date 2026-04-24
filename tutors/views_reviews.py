from __future__ import annotations

from rest_framework import generics
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from dashboard.permissions import IsTutor
from reviews.serializers import TutorRatingsSummaryOutSerializer, TutorReviewListItemSerializer
from reviews.services import get_tutor_ratings_summary, get_tutor_reviews_queryset


class CountResultsOnlyPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_paginated_response(self, data):
        return Response({"count": self.page.paginator.count, "results": data})


class TutorMeReviewsListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, IsTutor]
    serializer_class = TutorReviewListItemSerializer
    pagination_class = CountResultsOnlyPagination

    def get_queryset(self):
        rating = self.request.query_params.get("rating")
        has_reply = self.request.query_params.get("has_reply")
        ordering = self.request.query_params.get("ordering", "-created_at")

        rating_int = None
        if rating is not None:
            try:
                rating_int = int(rating)
            except Exception:
                rating_int = None

        has_reply_bool = None
        if has_reply is not None:
            val = str(has_reply).lower()
            if val in {"true", "1", "yes"}:
                has_reply_bool = True
            elif val in {"false", "0", "no"}:
                has_reply_bool = False

        return get_tutor_reviews_queryset(
            tutor_id=self.request.user.id,
            rating=rating_int,
            has_reply=has_reply_bool,
            ordering=ordering,
        )


class TutorMeRatingsSummaryView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    def get(self, request):
        data = get_tutor_ratings_summary(tutor_id=request.user.id)
        # serializer is mostly for schema/shape validation
        out = TutorRatingsSummaryOutSerializer(data=data)
        out.is_valid(raise_exception=True)
        return Response(out.data)
