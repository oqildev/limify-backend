from __future__ import annotations

from uuid import UUID

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.problem import problem
from dashboard.permissions import IsTutor, IsStudent
from reviews.serializers import ReviewReplyInSerializer, ReviewSubmitInSerializer, ReviewUpdateInSerializer
from reviews.services import (
    BookingNotCompleted,
    BookingNotFound,
    BookingNotParticipant,
    ReviewNotAllowed,
    ReviewNotFound,
    ReviewAlreadyExists,
    ReviewReplyAlreadyExists,
    create_review_reply,
    submit_review_by_student,
    update_review_by_student,
)


class ReviewSubmitView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def post(self, request):
        ser = ReviewSubmitInSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        lesson_id = ser.validated_data["lessonId"]
        rating = ser.validated_data["rating"]
        teaching_quality = ser.validated_data.get("teachingQuality")
        communication_skills = ser.validated_data.get("communicationSkills")
        punctuality = ser.validated_data.get("punctuality")
        lesson_preparation = ser.validated_data.get("lessonPreparation")
        is_anonymous = ser.validated_data.get("submitAnonymously", False)
        would_recommend = ser.validated_data.get("wouldRecommend", True)
        comment = ser.validated_data.get("comment")

        try:
            submit_review_by_student(
                student_id=request.user.id,
                lesson_id=lesson_id,
                rating=rating,
                teaching_quality=teaching_quality,
                communication_skills=communication_skills,
                punctuality=punctuality,
                lesson_preparation=lesson_preparation,
                is_anonymous=is_anonymous,
                would_recommend=would_recommend,
                comment=comment,
            )
        except BookingNotFound:
            return problem(404, "BOOKING_NOT_FOUND", request=request)
        except BookingNotParticipant:
            return problem(403, "NOT_PARTICIPANT", request=request)
        except BookingNotCompleted:
            return problem(422, "REVIEW_LESSON_NOT_COMPLETED", request=request)
        except ReviewAlreadyExists:
            return problem(409, "REVIEW_ALREADY_EXISTS", request=request)

        return Response({"ok": True})


class ReviewReplyCreateView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    def post(self, request, review_id: UUID):
        ser = ReviewReplyInSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        try:
            create_review_reply(
                tutor_id=request.user.id,
                review_public_id=review_id,
                reply=ser.validated_data["reply"],
            )
        except ReviewNotFound:
            return problem(404, "REVIEW_NOT_FOUND", request=request)
        except ReviewNotAllowed:
            return problem(403, "REVIEW_REPLY_NOT_ALLOWED", request=request)
        except ReviewReplyAlreadyExists:
            return problem(409, "REVIEW_REPLY_ALREADY_EXISTS", request=request)

        return Response({"ok": True})


class ReviewUpdateView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def patch(self, request, review_id: UUID):
        ser = ReviewUpdateInSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        try:
            update_review_by_student(
                student_id=request.user.id,
                review_public_id=review_id,
                rating=ser.validated_data.get("rating"),
                teaching_quality=ser.validated_data.get("teachingQuality"),
                communication_skills=ser.validated_data.get("communicationSkills"),
                punctuality=ser.validated_data.get("punctuality"),
                lesson_preparation=ser.validated_data.get("lessonPreparation"),
                is_anonymous=ser.validated_data.get("submitAnonymously"),
                would_recommend=ser.validated_data.get("wouldRecommend"),
                comment=ser.validated_data.get("comment"),
            )
        except ReviewNotFound:
            return problem(404, "REVIEW_NOT_FOUND", request=request)
        except ReviewNotAllowed:
            return problem(403, "REVIEW_NOT_ALLOWED", request=request)

        return Response({"ok": True})
