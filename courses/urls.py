"""
URL routes for Group Courses API.
"""
from django.urls import path

from .views import (
    # Public
    GroupCourseListView,
    GroupCourseDetailView,
    # Tutor management
    TutorCoursesView,
    TutorCourseDetailView,
    TutorCourseCoverTmpPresignView,
    TutorCourseCoverPresignView,
    TutorCoursePublishView,
    TutorCourseUnpublishView,
    TutorCourseCloseEnrollmentView,
    TutorCourseOpenEnrollmentView,
    TutorCourseArchiveView,
    TutorSessionsView,
    StartSessionView,
    EndSessionView,
    # Student subscription
    SubscribeView,
    MySubscriptionsView,
    SubscriptionDetailView,
    # Sessions
    CourseSessionsView,
    # Jitsi
    LessonJoinView,
    # Subscription Payment (FreedomPay)
    SubscriptionCheckoutView,
    SubscriptionPaymentWebhookView,
)

urlpatterns = [
    # =========================================================================
    # Public Course Browsing
    # =========================================================================
    path("courses", GroupCourseListView.as_view(), name="group-courses-list"),
    path("courses/<uuid:course_id>", GroupCourseDetailView.as_view(), name="group-course-detail"),
    
    # =========================================================================
    # Tutor Course Management
    # =========================================================================
    path("tutors/me/courses", TutorCoursesView.as_view(), name="tutor-courses"),
    path("tutors/me/courses/cover/presign", TutorCourseCoverTmpPresignView.as_view(), name="tutor-course-cover-presign-tmp"),
    path("tutors/me/courses/<uuid:course_id>", TutorCourseDetailView.as_view(), name="tutor-course-detail"),
    path("tutors/me/courses/<uuid:course_id>/publish", TutorCoursePublishView.as_view(), name="tutor-course-publish"),
    path("tutors/me/courses/<uuid:course_id>/unpublish", TutorCourseUnpublishView.as_view(), name="tutor-course-unpublish"),
    path("tutors/me/courses/<uuid:course_id>/close-enrollment", TutorCourseCloseEnrollmentView.as_view(), name="tutor-course-close-enrollment"),
    path("tutors/me/courses/<uuid:course_id>/open-enrollment", TutorCourseOpenEnrollmentView.as_view(), name="tutor-course-open-enrollment"),
    path("tutors/me/courses/<uuid:course_id>/archive", TutorCourseArchiveView.as_view(), name="tutor-course-archive"),
    path("tutors/me/courses/<uuid:course_id>/cover/presign", TutorCourseCoverPresignView.as_view(), name="tutor-course-cover-presign"),
    path("tutors/me/sessions", TutorSessionsView.as_view(), name="tutor-sessions"),
    
    # =========================================================================
    # Session Control (Tutor)
    # =========================================================================
    path("sessions/<uuid:session_id>/start", StartSessionView.as_view(), name="session-start"),
    path("sessions/<uuid:session_id>/end", EndSessionView.as_view(), name="session-end"),
    
    # =========================================================================
    # Student Subscriptions
    # =========================================================================
    path("subscriptions", MySubscriptionsView.as_view(), name="my-subscriptions"),
    path("subscriptions/subscribe", SubscribeView.as_view(), name="subscribe"),
    path("subscriptions/<uuid:subscription_id>", SubscriptionDetailView.as_view(), name="subscription-detail"),
    path("subscriptions/<uuid:subscription_id>/checkout", SubscriptionCheckoutView.as_view(), name="subscription-checkout"),
    
    # =========================================================================
    # Subscription Payment Webhook (FreedomPay)
    # =========================================================================
    path("subscriptions/payments/freedompay/webhook", SubscriptionPaymentWebhookView.as_view(), name="subscription-payment-webhook"),
    
    # =========================================================================
    # Course Sessions
    # =========================================================================
    path("courses/<uuid:course_id>/sessions", CourseSessionsView.as_view(), name="course-sessions"),

    # =========================================================================
    # Lesson Join (Jitsi)
    # =========================================================================
    path("lessons/<uuid:session_id>/join", LessonJoinView.as_view(), name="lesson-join"),
    
]
