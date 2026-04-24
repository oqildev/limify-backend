"""Auth related service layer & helpers.

Improved to:
 - Centralize OTP config via settings
 - Add explicit exception classes (no fragile substring matching)
 - Enforce max attempts & hourly (daily) limits
 - Better phone normalization errors
 - Provide small masking helper reused by views
"""

from dataclasses import dataclass
import random
import phonenumbers
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import RefreshToken
from django.conf import settings
from .models import SignupSession, OtpSendLog
from django.contrib.auth.base_user import AbstractBaseUser
from users.models import phone_lookup_variants

User = get_user_model()

# ================= Exceptions ================= #
class OTPBaseError(ValidationError):
    code = "AUTH_OTP_ERROR"

class OTPTooManySends(OTPBaseError):
    code = "AUTH_OTP_TOO_MANY_SENDS"

class OTPResendCooldown(OTPBaseError):
    code = "AUTH_OTP_RESEND_COOLDOWN"

class OTPExpired(OTPBaseError):
    code = "AUTH_OTP_EXPIRED"

class OTPInvalid(OTPBaseError):
    code = "AUTH_INVALID_OTP"

class OTPTooManyAttempts(OTPBaseError):
    code = "AUTH_OTP_TOO_MANY_ATTEMPTS"


class EmailTaken(ValidationError):
    code = "EMAIL_TAKEN"


def normalize_phone(phone: str) -> str:
    try:
        n = phonenumbers.parse(phone, None)
        if not phonenumbers.is_valid_number(n):  # type: ignore[arg-type]
            raise ValidationError("Invalid phone")
        return phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164)
    except Exception as exc:  # noqa: BLE001
        raise ValidationError("Invalid phone") from exc


def mask_phone(phone: str) -> str:
    # Show country code + first 2 significant and last 2 digits only
    digits = [c for c in phone if c.isdigit()]
    if len(digits) < 6:
        return phone[:2] + "***"
    return phone[:5] + "***" + phone[-2:]


def gen_code() -> str:
    """Generate OTP code.

    Mock rejimda (SMS_MODE=mock) STATIC_OTP_CODE ni qaytaradi,
    real rejimda random 6 xonali generatsiya.
    """
    if getattr(settings, "SMS_MODE", "mock") != "real":
        return getattr(settings, "STATIC_OTP_CODE", "123456")
    return f"{random.randint(0, 999999):06d}"


@dataclass(slots=True)
class OTPConfig:
    ttl: int
    resend_cooldown: int
    max_attempts: int
    hourly_limit: int
    daily_limit: int

    @classmethod
    def from_settings(cls) -> "OTPConfig":
        return cls(
            ttl=getattr(settings, "OTP_TTL_SECONDS", 120),
            resend_cooldown=getattr(settings, "OTP_RESEND_COOLDOWN", 60),
            max_attempts=getattr(settings, "OTP_MAX_TRIES", 5),
            hourly_limit=getattr(settings, "OTP_HOURLY_LIMIT", 10),
            daily_limit= getattr(settings, "OTP_DAILY_LIMIT", 10),  # fallback
        )


class SmsProvider:
    def send(self, phone: str, message: str):  # pragma: no cover (I/O)
        # PROD: real provider adapter to be injected
        print(f"[DEV SMS] to={phone} msg={message}")


class SignupService:
    def __init__(self, sms: SmsProvider, cfg: OTPConfig | None = None):
        self.sms = sms
        self.cfg = cfg or OTPConfig.from_settings()

    # --------- Limits --------- #
    def _count_period(self, phone: str, *, seconds: int) -> int:
        from django.utils.timezone import now, timedelta
        return SignupSession.objects.filter(
            phone=phone, created_at__gte=now() - timedelta(seconds=seconds)
        ).count()

    def _check_send_limits(self, phone: str):
        # hourly
        if self._count_period(phone, seconds=3600) >= self.cfg.hourly_limit:
            raise OTPTooManySends("Too many OTP requests (hour)")
        # daily
        if self._count_period(phone, seconds=86400) >= self.cfg.daily_limit:
            raise OTPTooManySends("Too many OTP requests (day)")

    # --------- Public API --------- #
    def start(self, *, role: str, phone: str, email: str | None, payload: dict) -> SignupSession:
        phone = normalize_phone(phone)
        self._check_send_limits(phone)
        # Email uniqueness: allow if email belongs to same phone's user; otherwise conflict
        if email:
            try:
                existing = User.objects.get(email__iexact=email)
                # if the same user (same phone) -> allow; otherwise conflict
                if existing.phone not in phone_lookup_variants(phone):
                    raise EmailTaken("Email already in use")
            except User.DoesNotExist:
                pass
        sess = SignupSession.objects.create(role=role, phone=phone, email=email, payload=payload)
        self._issue_and_send(sess)
        return sess

    def resend(self, sess: SignupSession) -> SignupSession:
        if sess.resend_at and timezone.now() < sess.resend_at:
            raise OTPResendCooldown("Resend cooldown")
        self._check_send_limits(sess.phone)
        self._issue_and_send(sess, is_resend=True)
        return sess

    def verify(self, sess: SignupSession, code: str) -> tuple[AbstractBaseUser, RefreshToken]:
        if sess.otp_expired:
            raise OTPExpired("OTP expired")
        if sess.attempts >= self.cfg.max_attempts:
            raise OTPTooManyAttempts("Too many attempts")

        sess.attempts += 1
        if not sess.check_otp(code):
            sess.save(update_fields=["attempts"])
            raise OTPInvalid("OTP invalid")

        # finalize user
        p = sess.payload or {}
        # If email provided, ensure it's not owned by another account
        if sess.email:
            other = User.objects.filter(email__iexact=sess.email).exclude(phone=sess.phone).first()
            if other:
                raise EmailTaken("Email already in use")
        variants = phone_lookup_variants(sess.phone)
        qs = User.objects.filter(phone__in=variants)
        if qs.count() > 1:
            raise ValidationError("Multiple accounts exist for this phone")
        user = qs.first()
        created = False
        if not user:
            user = User(
                phone=sess.phone,
                email=sess.email,
                first_name=p.get("firstName", ""),
                last_name=p.get("lastName", ""),
                is_active=True,
            )
            user.save()
            created = True
        else:
            # Normalize legacy stored phone into canonical E.164 if safe.
            if user.phone != sess.phone:
                # If another row already has canonical phone, abort.
                if User.objects.filter(phone=sess.phone).exclude(id=user.id).exists():
                    raise ValidationError("Phone conflict")
                user.phone = sess.phone
                user.save(update_fields=["phone"])
        # Update missing basic fields if user existed previously (idempotent signup restart)
        changed = False
        if not created:
            if sess.email and not user.email:
                # Before setting email, ensure no other user owns it (CI unique)
                other = User.objects.filter(email__iexact=sess.email).exclude(id=user.id).first()
                if other:
                    raise EmailTaken("Email already in use")
                user.email = sess.email; changed = True
            fn = p.get("firstName")
            ln = p.get("lastName")
            if fn and not user.first_name:
                user.first_name = fn; changed = True
            if ln and not user.last_name:
                user.last_name = ln; changed = True
        password = p.get("password")
        if password:
            user.set_password(password); changed = True
        if changed:
            user.save()
        elif created:
            # ensure newly created saved (already saved by create, safe)
            pass

        sess.is_verified = True
        sess.save(update_fields=["is_verified", "attempts"])

        refresh = RefreshToken.for_user(user)
        return user, refresh

    # --------- Internal helpers --------- #
    def _issue_and_send(self, sess: SignupSession, *, is_resend: bool = False) -> str:
        code = gen_code()
        sess.set_otp(code, self.cfg.ttl)
        sess.save(update_fields=["otp_hash", "otp_expires_at", "resend_at"])
        send_result = self.sms.send(sess.phone, f"Limify tasdiqlash kodi: {code}")
        status_code = provider_msg_id = None
        if isinstance(send_result, tuple) and len(send_result) >= 2:
            status_code = send_result[0]
            provider_msg_id = send_result[1]
        try:
            OtpSendLog.objects.create(
                session=sess,
                phone=sess.phone,
                provider=getattr(settings, "OTP_PROVIDER", "console"),
                is_resend=is_resend,
                code_len=len(code),
                code_suffix=code[-2:],
                meta={
                    "ttl": self.cfg.ttl,
                    "status_code": status_code,
                    "provider_msg_id": provider_msg_id,
                },
            )
        except Exception:  # pragma: no cover - logging faqat
            pass
        return code

