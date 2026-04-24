"""
Business logic services for Group Courses.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from django.db import models, transaction
from django.utils import timezone

from .models import (
    GroupCourse,
    CourseSchedule,
    CourseSession,
    CourseSubscription,
    SessionParticipant,
    SubscriptionPayment,
    GroupClassroom,
)


class CourseSessionGenerator:
    """
    Generates CourseSession objects based on course schedule.
    Called by Celery task when course starts or periodically.
    """

    def __init__(self, course: GroupCourse):
        self.course = course
        self.tz = ZoneInfo(course.tutor.timezone or "Asia/Tashkent")

    def generate_all_sessions(self) -> list[CourseSession]:
        """
        Generate all sessions for the entire course duration.
        Should be called when course starts.
        """
        if not self.course.start_date:
            return []

        schedules = list(self.course.schedules.all())
        if not schedules:
            return []

        sessions = []
        total_lessons = self.course.lessons_per_week * 4 * self.course.duration_months
        
        current_date = self.course.start_date
        end_date = current_date + timedelta(days=self.course.duration_months * 30)
        session_number = 1
        
        while current_date <= end_date and session_number <= total_lessons:
            for schedule in schedules:
                if current_date.weekday() == schedule.weekday:
                    # Create session for this day
                    start_dt = datetime.combine(
                        current_date,
                        schedule.start_time,
                        tzinfo=self.tz,
                    )
                    end_dt = start_dt + timedelta(minutes=self.course.lesson_duration_minutes)
                    
                    session = CourseSession(
                        course=self.course,
                        session_number=session_number,
                        start_at=start_dt,
                        end_at=end_dt,
                        room_uuid=f"group_{self.course.id}_{session_number}",
                        title=f"Session {session_number}",
                    )
                    sessions.append(session)
                    session_number += 1
                    
                    if session_number > total_lessons:
                        break
            
            current_date += timedelta(days=1)

        # Bulk create
        with transaction.atomic():
            CourseSession.objects.bulk_create(sessions, ignore_conflicts=True)
            
            # Create GroupClassroom for each session
            classrooms = [
                GroupClassroom(
                    session=session,
                    room_uuid=session.room_uuid,
                    title=session.title,
                )
                for session in sessions
            ]
            GroupClassroom.objects.bulk_create(classrooms, ignore_conflicts=True)

        return sessions

    def generate_month_sessions(self, year: int, month: int) -> list[CourseSession]:
        """
        Generate sessions for a specific month.
        Useful for incremental generation.
        """
        if not self.course.start_date:
            return []

        schedules = list(self.course.schedules.all())
        if not schedules:
            return []

        # Determine the month's date range
        first_day = date(year, month, 1)
        if month == 12:
            last_day = date(year + 1, 1, 1) - timedelta(days=1)
        else:
            last_day = date(year, month + 1, 1) - timedelta(days=1)

        # Find existing session numbers
        existing_max = self.course.sessions.aggregate(
            max_num=models.Max("session_number")
        )["max_num"] or 0

        sessions = []
        current_date = max(first_day, self.course.start_date)
        session_number = existing_max + 1

        while current_date <= last_day:
            for schedule in schedules:
                if current_date.weekday() == schedule.weekday:
                    # Check if session already exists for this date
                    start_dt = datetime.combine(
                        current_date,
                        schedule.start_time,
                        tzinfo=self.tz,
                    )
                    
                    if not CourseSession.objects.filter(
                        course=self.course,
                        start_at=start_dt,
                    ).exists():
                        end_dt = start_dt + timedelta(minutes=self.course.lesson_duration_minutes)
                        
                        session = CourseSession(
                            course=self.course,
                            session_number=session_number,
                            start_at=start_dt,
                            end_at=end_dt,
                            room_uuid=f"group_{self.course.id}_{session_number}",
                            title=f"Session {session_number}",
                        )
                        sessions.append(session)
                        session_number += 1

            current_date += timedelta(days=1)

        with transaction.atomic():
            CourseSession.objects.bulk_create(sessions, ignore_conflicts=True)
            
            classrooms = [
                GroupClassroom(
                    session=session,
                    room_uuid=session.room_uuid,
                    title=session.title,
                )
                for session in sessions
            ]
            GroupClassroom.objects.bulk_create(classrooms, ignore_conflicts=True)

        return sessions


class SubscriptionService:
    """
    Handles subscription lifecycle: create, renew, pause, cancel.
    """

    @staticmethod
    @transaction.atomic
    def create_subscription(
        course: GroupCourse,
        student,
        start_date: Optional[date] = None,
    ) -> CourseSubscription:
        """
        Create a new subscription for a student.
        """
        if start_date is None:
            start_date = course.start_date or date.today()

        end_date = start_date + timedelta(days=course.duration_months * 30)
        period_end = start_date + timedelta(days=30)

        subscription = CourseSubscription.objects.create(
            course=course,
            student=student,
            start_date=start_date,
            end_date=end_date,
            current_period_start=start_date,
            current_period_end=period_end,
            monthly_price_uzs=course.monthly_price_uzs,
            status=CourseSubscription.Status.PENDING,
        )

        # Create first payment
        SubscriptionService.create_payment_for_period(
            subscription=subscription,
            period_start=start_date,
            period_end=period_end,
        )

        return subscription

    @staticmethod
    def create_payment_for_period(
        subscription: CourseSubscription,
        period_start: date,
        period_end: date,
    ) -> SubscriptionPayment:
        """
        Create a payment record for a billing period.
        """
        billing_month = period_start.strftime("%Y-%m")
        due_date = period_start + timedelta(days=3)  # 3 days grace

        payment, created = SubscriptionPayment.objects.get_or_create(
            subscription=subscription,
            billing_month=billing_month,
            defaults={
                "period_start": period_start,
                "period_end": period_end,
                "amount_uzs": subscription.monthly_price_uzs,
                "due_date": due_date,
                "status": SubscriptionPayment.Status.PENDING,
            },
        )
        return payment

    @staticmethod
    @transaction.atomic
    def activate_subscription(subscription: CourseSubscription) -> None:
        """
        Activate subscription after successful first payment.
        """
        subscription.status = CourseSubscription.Status.ACTIVE
        subscription.save(update_fields=["status", "updated_at"])

        # Register student for all existing sessions
        sessions = subscription.course.sessions.filter(
            start_at__gte=timezone.now(),
            status=CourseSession.Status.SCHEDULED,
        )
        
        participants = [
            SessionParticipant(
                session=session,
                subscription=subscription,
                status=SessionParticipant.Status.REGISTERED,
            )
            for session in sessions
        ]
        SessionParticipant.objects.bulk_create(participants, ignore_conflicts=True)

    @staticmethod
    @transaction.atomic
    def renew_subscription(subscription: CourseSubscription) -> Optional[SubscriptionPayment]:
        """
        Renew subscription for next month.
        Called by Celery task before period end.
        """
        if subscription.status != CourseSubscription.Status.ACTIVE:
            return None

        if subscription.cancel_at_period_end:
            # Don't renew, mark as canceled
            subscription.status = CourseSubscription.Status.CANCELED
            subscription.canceled_at = timezone.now()
            subscription.save(update_fields=["status", "canceled_at", "updated_at"])
            return None

        # Calculate next period
        next_period_start = subscription.current_period_end
        next_period_end = next_period_start + timedelta(days=30)

        # Don't renew beyond course end date
        if next_period_start >= subscription.end_date:
            subscription.status = CourseSubscription.Status.COMPLETED
            subscription.save(update_fields=["status", "updated_at"])
            return None

        # Update subscription period
        subscription.current_period_start = next_period_start
        subscription.current_period_end = min(next_period_end, subscription.end_date)
        subscription.save(update_fields=[
            "current_period_start",
            "current_period_end",
            "updated_at",
        ])

        # Create payment for new period
        payment = SubscriptionService.create_payment_for_period(
            subscription=subscription,
            period_start=next_period_start,
            period_end=subscription.current_period_end,
        )

        return payment

    @staticmethod
    @transaction.atomic
    def pause_subscription(subscription: CourseSubscription, reason: str = "") -> None:
        """
        Pause subscription due to payment failure.
        """
        subscription.status = CourseSubscription.Status.PAUSED
        subscription.grace_period_end = timezone.now() + timedelta(days=3)
        subscription.save(update_fields=["status", "grace_period_end", "updated_at"])

    @staticmethod
    @transaction.atomic
    def cancel_subscription(
        subscription: CourseSubscription,
        reason: str = "",
        immediate: bool = False,
    ) -> None:
        """
        Cancel subscription.
        If immediate=False, cancels at period end.
        """
        if immediate:
            subscription.status = CourseSubscription.Status.CANCELED
            subscription.canceled_at = timezone.now()
            subscription.cancel_reason = reason
        else:
            subscription.cancel_at_period_end = True
            subscription.cancel_reason = reason

        subscription.save(update_fields=[
            "status",
            "canceled_at",
            "cancel_reason",
            "cancel_at_period_end",
            "updated_at",
        ])


class SessionAccessService:
    """
    Handles session access and attendance.
    """

    @staticmethod
    def can_join_session(user, session: CourseSession) -> tuple[bool, str]:
        """
        Check if user can join a session.
        Returns (can_join, reason).
        """
        # Check if tutor
        if session.course.tutor.user_id == user.id:
            return True, "tutor"

        # Check subscription
        subscription = CourseSubscription.objects.filter(
            course=session.course,
            student=user,
            status__in=[
                CourseSubscription.Status.ACTIVE,
                CourseSubscription.Status.TRIAL,
            ],
        ).first()

        if not subscription:
            return False, "no_active_subscription"

        # Check if session is within join window (15 min before to session end)
        now = timezone.now()
        join_window_start = session.start_at - timedelta(minutes=15)
        
        if now < join_window_start:
            return False, "too_early"
        
        if now > session.end_at:
            return False, "session_ended"

        return True, "student"

    @staticmethod
    @transaction.atomic
    def record_join(user, session: CourseSession) -> SessionParticipant:
        """
        Record when a student joins a session.
        """
        subscription = CourseSubscription.objects.get(
            course=session.course,
            student=user,
            status__in=[
                CourseSubscription.Status.ACTIVE,
                CourseSubscription.Status.TRIAL,
            ],
        )

        participant, created = SessionParticipant.objects.get_or_create(
            session=session,
            subscription=subscription,
            defaults={"status": SessionParticipant.Status.REGISTERED},
        )

        participant.record_join()
        return participant

    @staticmethod
    def record_leave(user, session: CourseSession) -> Optional[SessionParticipant]:
        """
        Record when a student leaves a session.
        """
        try:
            participant = SessionParticipant.objects.get(
                session=session,
                subscription__student=user,
            )
            participant.record_leave()
            return participant
        except SessionParticipant.DoesNotExist:
            return None

