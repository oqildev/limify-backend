from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from drf_spectacular.utils import extend_schema, OpenApiExample
from .permissions import IsStudent, IsTutor
from .serializers import StudentDashboardOut, TutorDashboardOut
from .services import get_student_dashboard, get_tutor_dashboard, get_tz_from_header


@extend_schema(
    responses=StudentDashboardOut,
    examples=[OpenApiExample("Student dashboard", value={
        "role":"student","profileProgress":{"ok":True,"data":{"completion":0.0,"label":"Boshlanish"}},
        "summaryCards":{"ok":True,"data":{"totalLessons":0,"favoriteTutors":0,"ongoingLessons":0,"avgRatingGiven":0}},
        "nextLesson":{"ok":True,"data":None},
        "recommendedTutors":{"ok":True,"data":[]},
        "upcomingLessons":{"ok":True,"data":[]},
        "learningProgress":{"ok":True,"data":{"levelLabel":None,"hoursThisMonth":0,"completedLessons":0,"avgRating":0,"goalsProgress":0}},
        "recentMessages":{"ok":True,"data":[]},
        "tasks":{"ok":True,"data":[]},
        "reviewsPending":{"ok":True,"data":{"count":0,"items":[]}},
        "notifications":{"ok":True,"data":{"unread":0,"items":[]}}
    })]
)
class StudentDashboardView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        tz = get_tz_from_header(request)
        data = get_student_dashboard(request.user.id, tz)
        return Response(data)


@extend_schema(
    responses=TutorDashboardOut,
    examples=[OpenApiExample("Tutor dashboard", value={
        "role":"tutor","profileProgress":{"ok":True,"data":{"completion":0.0,"label":"Boshlanish"}},
        "summaryCards":{"ok":True,"data":{"totalLessons":0,"taughtStudents":0,"avgRating":0,"totalEarningsUzs":0}},
        "todayLessons":{"ok":True,"data":[]},
        "bookingRequests":{"ok":True,"data":[]},
        "thisMonthStats":{"ok":True,"data":{"completionRate":0,"responseTimeAvg":"0","newStudents":0,"monthlyEarningsUzs":0}}
    })]
)
class TutorDashboardView(APIView):
    permission_classes = [IsAuthenticated, IsTutor]

    def get(self, request):
        tz = get_tz_from_header(request)
        data = get_tutor_dashboard(request.user.id, tz)
        return Response(data)
