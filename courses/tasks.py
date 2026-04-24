"""
Celery tasks for Group Courses.

Tasks:
- Session auto-generation
- Subscription renewal
- Payment reminders
- Expired subscription handling
"""
from datetime import date, timedelta
from typing import Optional

from celery import shared_task
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import (
    GroupCourse,
    CourseSession,
    CourseSubscription,
    SubscriptionPayment,
    SessionParticipant,
)
from .services import CourseSessionGenerator, SubscriptionService
from notifications.services.in_app import create_in_app_notification


# ============================================================================
# Session Generation Tasks
# ============================================================================

@shared_task(name="courses.generate_course_sessions")
def generate_course_sessions(course_id: str) -> dict:
    """
    Generate all sessions for a course.
    Called when course is published.
    """
    try:
        course = GroupCourse.objects.get(id=course_id)
    except GroupCourse.DoesNotExist:
        return {"error": "Course not found", "course_id": course_id}

    generator = CourseSessionGenerator(course)
    sessions = generator.generate_all_sessions()

    return {
        "course_id": course_id,
        "sessions_created": len(sessions),
    }


@shared_task(name="courses.generate_monthly_sessions")
def generate_monthly_sessions() -> dict:
    """
    Generate sessions for the upcoming month for all active courses.
    Should run on 1st of each month via Celery Beat.
    """
    today = date.today()
    next_month = today.replace(day=1) + timedelta(days=32)
    next_month = next_month.replace(day=1)

    courses = GroupCourse.objects.filter(
        status__in=[
            GroupCourse.Status.PUBLISHED,
            GroupCourse.Status.IN_PROGRESS,
        ]
    )

    results = []
    for course in courses:
        generator = CourseSessionGenerator(course)
        sessions = generator.generate_month_sessions(next_month.year, next_month.month)
        results.append({
            "course_id": str(course.id),
            "sessions_created": len(sessions),
        })

    return {
        "month": next_month.strftime("%Y-%m"),
        "courses_processed": len(results),
        "results": results,
    }


# ============================================================================
# Subscription Renewal Tasks
# ============================================================================

@shared_task(name="courses.process_subscription_renewals")
def process_subscription_renewals() -> dict:
    """
    Process subscription renewals for subscriptions ending soon.
    Should run daily via Celery Beat.
    """
    today = date.today()
    # Find subscriptions ending in 3 days
    renewal_date = today + timedelta(days=3)

    subscriptions = CourseSubscription.objects.filter(
        status=CourseSubscription.Status.ACTIVE,
        current_period_end=renewal_date,
        cancel_at_period_end=False,
    )

    renewed = 0
    failed = 0

    for subscription in subscriptions:
        try:
            payment = SubscriptionService.renew_subscription(subscription)
            if payment:
                renewed += 1
        except Exception as e:
            failed += 1
            # Log error
            import logging
            logging.error(f"Subscription renewal failed: {subscription.id} - {e}")

    return {
        "date": today.isoformat(),
        "renewed": renewed,
        "failed": failed,
    }


@shared_task(name="courses.check_overdue_payments")
def check_overdue_payments() -> dict:
    """
    Check for overdue payments and pause subscriptions if needed.
    Should run daily via Celery Beat.
    """
    today = date.today()
    
    # Find pending payments past due date
    overdue_payments = SubscriptionPayment.objects.filter(
        status=SubscriptionPayment.Status.PENDING,
        due_date__lt=today,
    ).select_related("subscription")

    paused = 0
    for payment in overdue_payments:
        subscription = payment.subscription
        
        # Check grace period (3 days after due date)
        grace_end = payment.due_date + timedelta(days=3)
        
        if today > grace_end and subscription.status == CourseSubscription.Status.ACTIVE:
            SubscriptionService.pause_subscription(
                subscription,
                reason="Payment overdue",
            )
            paused += 1

    return {
        "date": today.isoformat(),
        "overdue_payments": overdue_payments.count(),
        "subscriptions_paused": paused,
    }


@shared_task(name="courses.expire_subscriptions")
def expire_subscriptions() -> dict:
    """
    Mark subscriptions as expired when they reach end date.
    Should run daily via Celery Beat.
    """
    today = date.today()

    expired = CourseSubscription.objects.filter(
        status__in=[
            CourseSubscription.Status.ACTIVE,
            CourseSubscription.Status.PAUSED,
        ],
        end_date__lt=today,
    ).update(status=CourseSubscription.Status.EXPIRED)

    return {
        "date": today.isoformat(),
        "expired": expired,
    }


@shared_task(name="courses.complete_finished_courses")
def complete_finished_courses() -> dict:
    """
    Mark courses as completed when all sessions are done.
    Should run daily via Celery Beat.
    """
    now = timezone.now()

    # Find courses where all sessions are completed
    courses = GroupCourse.objects.filter(
        status=GroupCourse.Status.IN_PROGRESS,
    )

    completed = 0
    for course in courses:
        # Check if all sessions are completed
        pending_sessions = course.sessions.filter(
            status__in=[
                CourseSession.Status.SCHEDULED,
                CourseSession.Status.LIVE,
            ]
        ).exists()

        if not pending_sessions:
            course.status = GroupCourse.Status.COMPLETED
            course.save(update_fields=["status", "updated_at"])
            
            # Complete all active subscriptions
            CourseSubscription.objects.filter(
                course=course,
                status=CourseSubscription.Status.ACTIVE,
            ).update(status=CourseSubscription.Status.COMPLETED)
            
            completed += 1

    return {
        "date": now.date().isoformat(),
        "completed_courses": completed,
    }


# ============================================================================
# Notification Tasks
# ============================================================================

@shared_task(name="courses.send_session_reminders")
def send_session_reminders() -> dict:
    """
    Send reminders for upcoming sessions.
    Should run hourly via Celery Beat.
    """
    now = timezone.now()
    reminder_window_start = now + timedelta(hours=1)
    reminder_window_end = now + timedelta(hours=2)

    sessions = CourseSession.objects.filter(
        status=CourseSession.Status.SCHEDULED,
        start_at__gte=reminder_window_start,
        start_at__lt=reminder_window_end,
    ).select_related("course", "course__tutor")

    reminders_sent = 0
    for session in sessions:
        # Get all active subscribers
        subscriptions = CourseSubscription.objects.filter(
            course=session.course,
            status__in=[
                CourseSubscription.Status.ACTIVE,
                CourseSubscription.Status.TRIAL,
            ],
        ).select_related("student")

        for subscription in subscriptions:
            # Send notification (integrate with notifications app)
            try:
                from notifications.services.push import send_push_notification
                send_push_notification(
                    user=subscription.student,
                    title=f"Dars 1 soatda boshlanadi",
                    body=f"{session.course.title} - Session #{session.session_number}",
                    data={
                        "type": "session_reminder",
                        "session_id": str(session.id),
                        "course_id": str(session.course.id),
                    },
                )
                reminders_sent += 1
            except Exception:
                pass  # Notification service may not be available

        # Also notify tutor
        try:
            from notifications.services.push import send_push_notification
            send_push_notification(
                user=session.course.tutor.user,
                title=f"Dars 1 soatda boshlanadi",
                body=f"{session.course.title} - Session #{session.session_number}",
                data={
                    "type": "session_reminder",
                    "session_id": str(session.id),
                    "course_id": str(session.course.id),
                },
            )
            reminders_sent += 1
        except Exception:
            pass

    return {
        "sessions_processed": sessions.count(),
        "reminders_sent": reminders_sent,
    }


@shared_task(name="courses.send_payment_reminders")
def send_payment_reminders() -> dict:
    """
    Send payment reminders for upcoming due dates.
    Should run daily via Celery Beat.
    """
    today = date.today()
    reminder_date = today + timedelta(days=2)  # 2 days before due

    payments = SubscriptionPayment.objects.filter(
        status=SubscriptionPayment.Status.PENDING,
        due_date=reminder_date,
    ).select_related("subscription", "subscription__student", "subscription__course")

    reminders_sent = 0
    for payment in payments:
        try:
            from notifications.services.push import send_push_notification
            send_push_notification(
                user=payment.subscription.student,
                title="To'lov eslatmasi",
                body=f"{payment.subscription.course.title} uchun to'lov: {payment.amount_uzs:,} UZS",
                data={
                    "type": "payment_reminder",
                    "payment_id": str(payment.id),
                    "subscription_id": str(payment.subscription.id),
                },
            )
            reminders_sent += 1
        except Exception:
            pass

    return {
        "payments_processed": payments.count(),
        "reminders_sent": reminders_sent,
    }


# ============================================================================
# Session Status Tasks
# ============================================================================

@shared_task(name="courses.auto_start_sessions")
def auto_start_sessions() -> dict:
    """
    Auto-mark sessions as LIVE when start time arrives.
    Should run every 5 minutes via Celery Beat.
    """
    now = timezone.now()
    
    # Sessions that should have started in the last 10 minutes
    window_start = now - timedelta(minutes=10)

    sessions = CourseSession.objects.filter(
        status=CourseSession.Status.SCHEDULED,
        start_at__lte=now,
        start_at__gte=window_start,
    )

    started = sessions.update(status=CourseSession.Status.LIVE)

    return {
        "sessions_started": started,
    }


@shared_task(name="courses.auto_complete_sessions")
def auto_complete_sessions() -> dict:
    """
    Auto-mark sessions as COMPLETED when end time passes.
    Should run every 15 minutes via Celery Beat.
    """
    now = timezone.now()

    sessions = CourseSession.objects.filter(
        status=CourseSession.Status.LIVE,
        end_at__lt=now,
    )

    session_ids = list(sessions.values_list("id", flat=True))
    completed = sessions.update(status=CourseSession.Status.COMPLETED)

    # Mark registered (not attended) as absent
    SessionParticipant.objects.filter(
        session_id__in=session_ids,
        status=SessionParticipant.Status.REGISTERED,
    ).update(status=SessionParticipant.Status.ABSENT)

    return {
        "sessions_completed": completed,
    }


# ============================================================================
# Payment Processing Task
# ============================================================================

@shared_task(name="courses.process_payment_webhook")
def process_payment_webhook(payment_id: str, provider_ref: str, status: str) -> dict:
    """
    Process payment webhook from payment provider.
    Called by webhook endpoint.
    """
    try:
        payment = SubscriptionPayment.objects.select_related(
            "subscription"
        ).get(id=payment_id)
    except SubscriptionPayment.DoesNotExist:
        return {"error": "Payment not found", "payment_id": payment_id}

    if status == "paid":
        with transaction.atomic():
            payment.mark_paid(provider_ref)
            
            subscription = payment.subscription
            
            # Activate subscription if pending
            if subscription.status == CourseSubscription.Status.PENDING:
                SubscriptionService.activate_subscription(subscription)
            
            # Reactivate if paused
            elif subscription.status == CourseSubscription.Status.PAUSED:
                subscription.status = CourseSubscription.Status.ACTIVE
                subscription.grace_period_end = None
                subscription.save(update_fields=["status", "grace_period_end", "updated_at"])

            create_in_app_notification(
                user_id=subscription.student_id,
                notif_type="payment.subscription.paid",
                title_key="NOTIF_PAYMENT_PAID_TITLE",
                body_key="NOTIF_PAYMENT_PAID_BODY",
                payload={
                    "title": "To'lov muvaffaqiyatli",
                    "paymentId": str(payment.id),
                    "subscriptionId": str(subscription.id),
                    "amount": payment.amount_uzs,
                    "providerRef": provider_ref,
                },
            )
            create_in_app_notification(
                user_id=subscription.course.tutor.user_id,
                notif_type="payment.subscription.received",
                title_key="NOTIF_PAYMENT_RECEIVED_TITLE",
                body_key="NOTIF_PAYMENT_RECEIVED_BODY",
                payload={
                    "title": "Yangi to'lov qabul qilindi",
                    "paymentId": str(payment.id),
                    "subscriptionId": str(subscription.id),
                    "amount": payment.amount_uzs,
                    "studentId": subscription.student_id,
                },
            )

        return {
            "payment_id": payment_id,
            "status": "paid",
            "subscription_status": subscription.status,
        }

    elif status == "failed":
        payment.status = SubscriptionPayment.Status.FAILED
        payment.retry_count += 1
        payment.last_error = f"Payment failed: {provider_ref}"
        payment.save(update_fields=["status", "retry_count", "last_error", "updated_at"])

        create_in_app_notification(
            user_id=payment.subscription.student_id,
            notif_type="payment.subscription.failed",
            title_key="NOTIF_PAYMENT_FAILED_TITLE",
            body_key="NOTIF_PAYMENT_FAILED_BODY",
            payload={
                "title": "To'lov muvaffaqiyatsiz",
                "paymentId": str(payment.id),
                "subscriptionId": str(payment.subscription_id),
                "providerRef": provider_ref,
            },
        )

        return {
            "payment_id": payment_id,
            "status": "failed",
        }

    return {"payment_id": payment_id, "status": status}
