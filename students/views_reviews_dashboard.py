from __future__ import annotations

import csv
from datetime import datetime

from django.http import HttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.response import item_response, list_response
from dashboard.permissions import IsStudent
from reviews.services import (
    get_student_pending_review_teachers,
    get_student_rating_distribution,
    get_student_review_achievements,
    get_student_reviews_queryset,
    get_student_reviews_summary,
)
from students.serializers_reviews import StudentPendingReviewItemSerializer, StudentReviewListItemSerializer


class StudentMeReviewsSummaryView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        data = get_student_reviews_summary(student_id=request.user.id)
        return item_response(data)


class StudentMeReviewsRatingDistributionView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        items = get_student_rating_distribution(student_id=request.user.id)
        total = sum(i["count"] for i in items)
        return list_response(items=items, total=total)


class StudentMeReviewsAchievementsView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        data = get_student_review_achievements(student_id=request.user.id)
        return item_response(data)


class StudentMeReviewsRecentActivityView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        try:
            limit = int(request.query_params.get("limit", "3"))
        except Exception:
            limit = 3
        limit = max(1, min(20, limit))

        qs = get_student_reviews_queryset(student_id=request.user.id)[:limit]
        data = StudentReviewListItemSerializer(qs, many=True).data
        return list_response(items=data, total=len(data))


class StudentMePendingReviewsView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        # For UI convenience: same payload as `pendingOnly=true`, but standardized list response.
        from reviews.services import get_student_pending_sessions_queryset

        qs = get_student_pending_sessions_queryset(student_id=request.user.id)
        data = StudentPendingReviewItemSerializer(qs, many=True).data
        return list_response(items=data, total=len(data))


class StudentMePendingReviewTeachersView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        items = get_student_pending_review_teachers(student_id=request.user.id)
        return list_response(items=items, total=len(items))


class StudentMeReviewsExportView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        qs = get_student_reviews_queryset(student_id=request.user.id)

        resp = HttpResponse(content_type="text/csv")
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        resp["Content-Disposition"] = f'attachment; filename="my_reviews_{ts}.csv"'

        w = csv.writer(resp)
        w.writerow(
            [
                "reviewId",
                "tutorId",
                "tutorName",
                "subject",
                "rating",
                "teachingQuality",
                "communicationSkills",
                "punctuality",
                "lessonPreparation",
                "wouldRecommend",
                "submitAnonymously",
                "comment",
                "reviewedAt",
                "helpfulCount",
            ]
        )

        for r in qs:
            w.writerow(
                [
                    str(getattr(r, "public_id", "")),
                    getattr(r, "tutor_id", ""),
                    StudentReviewListItemSerializer().get_tutorName(r),
                    StudentReviewListItemSerializer().get_subject(r),
                    getattr(r, "rating", ""),
                    getattr(r, "teaching_quality", ""),
                    getattr(r, "communication_skills", ""),
                    getattr(r, "punctuality", ""),
                    getattr(r, "lesson_preparation", ""),
                    getattr(r, "would_recommend", ""),
                    getattr(r, "is_anonymous", ""),
                    getattr(r, "comment", ""),
                    StudentReviewListItemSerializer().get_reviewedAt(r),
                    getattr(r, "helpfulCount", ""),
                ]
            )

        return resp
