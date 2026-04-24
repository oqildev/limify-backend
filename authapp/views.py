# authapp/views.py
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiExample
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework import permissions
from django.shortcuts import get_object_or_404
from .serializers import (
    SignupStartSerializer, SignupVerifySerializer, LoginSerializer, SignupResendSerializer
)
from django.conf import settings
from .services import (
    SignupService,
    normalize_phone,
    mask_phone,
    OTPInvalid,
    OTPExpired,
    OTPResendCooldown,
    OTPTooManyAttempts,
    OTPTooManySends,
    EmailTaken,
)
from notifications.services.sms_provider import get_sms_provider
from .models import SignupSession
from students.models import StudentProfile  # noqa: F401
from tutors.models import TutorProfile  # noqa: F401
from .throttles import PhoneSignupThrottle, IpSignupThrottle, LoginThrottle
from users.models import UserDevice
from django.contrib.auth import get_user_model
from django.contrib.auth.base_user import AbstractBaseUser
from rest_framework.permissions import IsAuthenticated
from users.models import phone_lookup_variants
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken, OutstandingToken, BlacklistedToken
from drf_spectacular.types import OpenApiTypes
import logging

from core.onboarding import student_state, tutor_state

from .cookies import set_auth_cookies, clear_auth_cookies, get_refresh_from_request

log = logging.getLogger("auth.audit")
from .models import AuditLog  # noqa: E402


def _compute_roles(user) -> tuple[list[str], str]:
    roles: list[str] = []
    try:
        if hasattr(user, "student_profile") and user.student_profile is not None:  # type: ignore[attr-defined]
            roles.append("student")
    except Exception:
        pass
    try:
        if hasattr(user, "tutor_profile") and user.tutor_profile is not None:  # type: ignore[attr-defined]
            roles.append("tutor")
    except Exception:
        pass
    try:
        if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
            roles = ["admin"] + [r for r in roles if r != "admin"]
    except Exception:
        pass

    if "admin" in roles:
        primary_role = "admin"
    elif "tutor" in roles:
        primary_role = "tutor"
    elif "student" in roles:
        primary_role = "student"
    else:
        primary_role = ""
    return roles, primary_role


def _compute_avatar_url(user, primary_role: str | None = None) -> str | None:
    primary_role = (primary_role or "").strip()

    tp = getattr(user, "tutor_profile", None)
    sp = getattr(user, "student_profile", None)

    def _tutor_avatar(tp_obj) -> str | None:
        url = (getattr(tp_obj, "avatar_url", None) or "").strip()
        if url:
            return url
        asset_id = (getattr(tp_obj, "avatar_asset_id", None) or "").strip()
        if not asset_id:
            return None
        cdn_base = (getattr(settings, "ASSETS_CDN_BASE", "https://cdn.example.com") or "").rstrip("/")
        return f"{cdn_base}/assets/{asset_id}"

    if primary_role == "tutor" and tp is not None:
        return _tutor_avatar(tp)
    if primary_role == "student" and sp is not None:
        url = (getattr(sp, "avatar_url", None) or "").strip()
        return url or None

    if tp is not None:
        url = _tutor_avatar(tp)
        if url:
            return url
    if sp is not None:
        url = (getattr(sp, "avatar_url", None) or "").strip()
        if url:
            return url
    return None

@extend_schema(description="Refresh token yangilash (rotation sozlangan bo'lsa refresh ham). device_id claim saqlanadi.")
class TokenRefreshCamelView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes: list = []

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):  # type: ignore[override]
        refresh_str = get_refresh_from_request(request)
        if not refresh_str:
            return Response({"detail": "Refresh token required", "code": "AUTH_REFRESH_REQUIRED"}, status=400)
        try:
            old_refresh = RefreshToken(refresh_str)
        except TokenError:
            return Response({"detail": "Invalid refresh token", "code": "AUTH_INVALID_REFRESH"}, status=401)
        device_id = old_refresh.get('device_id')
        user_id = old_refresh.get('user_id')
        user = User.objects.filter(id=user_id).first() if user_id is not None else None
        if not user:
            return Response({"detail": "User not found", "code": "AUTH_USER_NOT_FOUND"}, status=401)
        # rotation logic
        rotate = settings.SIMPLE_JWT.get("ROTATE_REFRESH_TOKENS", False)
        blacklist_after = settings.SIMPLE_JWT.get("BLACKLIST_AFTER_ROTATION", False)
        if rotate:
            if blacklist_after:
                try:
                    old_refresh.blacklist()
                except Exception:  # pragma: no cover
                    pass
            # create new refresh token for same user
            new_refresh = RefreshToken.for_user(user)
            _inject_auth_claims(new_refresh, user, device_id)
            new_access = new_refresh.access_token
            _inject_auth_claims(new_access, user, device_id)
            body = {}
            if getattr(settings, "AUTH_RETURN_ACCESS_IN_BODY", True):
                body["accessToken"] = str(new_access)
            if getattr(settings, "AUTH_RETURN_REFRESH_IN_BODY", False):
                body["refreshToken"] = str(new_refresh)
            resp = Response(body)
            set_auth_cookies(resp, request=request, access_token=str(new_access), refresh_token=str(new_refresh))
            return resp
        else:
            # no rotation: issue new access only
            access = old_refresh.access_token
            _inject_auth_claims(access, user, device_id)
            body = {}
            if getattr(settings, "AUTH_RETURN_ACCESS_IN_BODY", True):
                body["accessToken"] = str(access)
            resp = Response(body)
            set_auth_cookies(resp, request=request, access_token=str(access), refresh_token=None)
            return resp

User = get_user_model()

def _inject_device_claim(token, device_id: str | None):
    if device_id:
        token['device_id'] = device_id
    return token


def _inject_user_uuid_claim(token, user: AbstractBaseUser | None):
    if not user:
        return token
    user_uuid = getattr(user, "uuid", None)
    if user_uuid:
        token["userId"] = str(user_uuid)
    return token


def _inject_auth_claims(token, user: AbstractBaseUser | None, device_id: str | None):
    _inject_device_claim(token, device_id)
    _inject_user_uuid_claim(token, user)
    return token

def jwt_pair(user: AbstractBaseUser, device_id: str | None = None) -> dict:
    refresh = RefreshToken.for_user(user)
    _inject_auth_claims(refresh, user, device_id)
    access = refresh.access_token
    _inject_auth_claims(access, user, device_id)
    return {"accessToken": str(access), "refreshToken": str(refresh)}

@extend_schema(
    request=SignupStartSerializer,
    responses={200: OpenApiTypes.OBJECT},
    examples=[OpenApiExample(
        'SignupStart',
        value={"phone": "+998901234567", "role": "student", "firstName": "Ali", "lastName": "Valiyev", "birthDate": "2005-01-01", "location": "Tashkent", "password": "Secret123!", "acceptTerms": True}
    )],
    description="Boshlang'ich signup OTP yuborish. Mock rejimda mockCode qaytadi.")
class SignupStartView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [PhoneSignupThrottle, IpSignupThrottle]

    def post(self, request):
        s = SignupStartSerializer(data=request.data)
        try:
            s.is_valid(raise_exception=True)
        except Exception:
            if hasattr(s, 'errors') and s.errors.get('email') and any(
                'already in use' in str(e).lower() for e in s.errors['email']
            ):
                from core.problem import problem
                return problem(409, "EMAIL_TAKEN", request=request)
            raise
        data = s.validated_data
        if not data["acceptTerms"]:
            return Response({"detail": "Terms required", "code": "AUTH_TERMS_REQUIRED"}, status=400)

        phone = data["phone"]
        # Enforce uniqueness at signup boundary: if phone already exists, do not start OTP signup.
        # This prevents accidentally onboarding into an existing (possibly approved) tutor account.
        try:
            phone_norm = normalize_phone(phone)
        except Exception:
            return Response({"detail": "Invalid phone", "code": "AUTH_INVALID_PHONE"}, status=400)

        existing_user = User.objects.filter(phone__in=phone_lookup_variants(phone_norm)).first()
        if existing_user:
            return Response(
                {
                    "detail": "Phone already registered",
                    "code": "PHONE_TAKEN",
                },
                status=409,
            )
        # Build payload role-aware (tutor: minimal, student: full)
        if data["role"] == "student":
            payload = {
                "firstName": data.get("firstName", ""),
                "lastName": data.get("lastName", ""),
                "birthDate": str(data.get("birthDate")) if data.get("birthDate") else None,
                "location": data.get("location", ""),
                "email": data.get("email", ""),
                "password": data["password"],
            }
        else:  # tutor
            payload = {
                "password": data["password"],
                "email": data.get("email", ""),
                # optional hints if provided
                "firstName": data.get("firstName", ""),
                "lastName": data.get("lastName", ""),
            }
        # Dynamic provider (Eskiz yoki Console) settings.SMS_MODE ga qarab
        svc = SignupService(get_sms_provider())
        try:
            sess = svc.start(role=data["role"], phone=phone, email=data.get("email"), payload=payload)
        except EmailTaken as e:
            return Response({"detail": str(e), "code": e.code}, status=409)
        except Exception as e:
            return Response({"detail": str(e)}, status=400)
        resp = {
            "signupToken": str(sess.id),
            "otp": {
                "expiresIn": getattr(settings, "OTP_TTL_SECONDS", 120),
                "resendIn": getattr(settings, "OTP_RESEND_COOLDOWN", 60),
                "masked": mask_phone(normalize_phone(phone)),
            },
            "next": "sms",
        }
        if getattr(settings, "SMS_MODE", "mock") != "real":
            # STATIC_OTP_CODE orqali frontend test qilishi uchun
            resp["otp"]["mockCode"] = getattr(settings, "STATIC_OTP_CODE", "123456")
        return Response(resp)

@extend_schema(request=SignupResendSerializer, responses={200: OpenApiTypes.OBJECT}, description="OTP qayta yuborish")
class SignupResendView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        s = SignupResendSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        sess = get_object_or_404(SignupSession, id=s.validated_data["signupToken"])
        try:
            SignupService(get_sms_provider()).resend(sess)
        except OTPResendCooldown as e:
            return Response({"detail": str(e), "code": e.code}, status=429)
        except OTPTooManySends as e:
            return Response({"detail": str(e), "code": e.code}, status=429)
        except Exception as e:  # noqa: BLE001
            return Response({"detail": str(e), "code": "AUTH_SIGNUP_ERROR"}, status=400)
        from django.conf import settings
        resp = {
            "expiresIn": getattr(settings, "OTP_TTL_SECONDS", 120),
            "resendIn": getattr(settings, "OTP_RESEND_COOLDOWN", 60)
        }
        if getattr(settings, "SMS_MODE", "mock") != "real":
            resp["mockCode"] = getattr(settings, "STATIC_OTP_CODE", "123456")
        return Response(resp)

@extend_schema(request=SignupVerifySerializer, responses={200: OpenApiTypes.OBJECT}, description="OTP verifikatsiya va JWT juftlik. deviceId berilsa token payload device_id bilan.")
class SignupVerifyView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        s = SignupVerifySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        sess = get_object_or_404(SignupSession, id=s.validated_data["signupToken"])
        try:
            user, refresh = SignupService(get_sms_provider()).verify(sess, s.validated_data["code"])
        except OTPExpired as e:
            return Response({"detail": e.message if hasattr(e, 'message') else str(e), "code": e.code}, status=400)
        except OTPInvalid as e:
            return Response({"detail": e.message if hasattr(e, 'message') else str(e), "code": e.code}, status=400)
        except OTPTooManyAttempts as e:
            return Response({"detail": e.message if hasattr(e, 'message') else str(e), "code": e.code}, status=429)
        except EmailTaken as e:
            return Response({"detail": str(e), "code": e.code}, status=409)
        except Exception as e:  # noqa: BLE001
            return Response({"detail": str(e), "code": "AUTH_SIGNUP_ERROR"}, status=400)
        # Role specific draft profile creation (if not exists) using payload basics
        payload = sess.payload or {}
        if sess.role == "student":
            sp, created = StudentProfile.objects.get_or_create(user=user, defaults={
                "first_name": payload.get("firstName", ""),
                "last_name": payload.get("lastName", ""),
                "birth_date": payload.get("birthDate") or None,
                "location": payload.get("location", ""),
            })
            # decide next step from canonical onboarding state
            next_step = student_state(user).get("next", "learning_profile")
        else:  # tutor
            # Tutor onboarding basic keyin to'ldiriladi, shu yerda faqat draft profilini yarating
            tp, _ = TutorProfile.objects.get_or_create(user=user, defaults={
                "first_name": payload.get("firstName", ""),
                "last_name": payload.get("lastName", ""),
                "email": sess.email or payload.get("email", ""),
            })
            next_step = tutor_state(user).get("next", "profile_basic")

        full_name_raw = f"{user.first_name} {user.last_name}".strip()
        if not full_name_raw:
            # Fallback: phone or None (API contract simplicity: empty -> phone)
            full_name_raw = user.phone
        device_id = s.validated_data.get("deviceId")
        _inject_user_uuid_claim(refresh, user)
        if device_id:
            _inject_auth_claims(refresh, user, device_id)
            access_tok = refresh.access_token
            _inject_auth_claims(access_tok, user, device_id)
        else:
            access_tok = refresh.access_token
            _inject_user_uuid_claim(access_tok, user)

        avatar_url = _compute_avatar_url(user, sess.role)
        body = {
            **({"accessToken": str(access_tok)} if getattr(settings, "AUTH_RETURN_ACCESS_IN_BODY", True) else {}),
            **({"refreshToken": str(refresh)} if getattr(settings, "AUTH_RETURN_REFRESH_IN_BODY", False) else {}),
            "user": {
                "id": user.id,
                "firstName": user.first_name or "",
                "lastName": user.last_name or "",
                "fullName": full_name_raw,
                "avatarUrl": avatar_url or "",
                "primaryRole": sess.role,
                "createdAt": user.date_joined.isoformat(),
            },
            "onboarding": {"role": sess.role, "next": next_step}
        }
        resp = Response(body)
        set_auth_cookies(resp, request=request, access_token=str(access_tok), refresh_token=str(refresh))
        if device_id:
            device, _ = UserDevice.objects.update_or_create(
                user=user,
                device_id=device_id,
                defaults={
                    "platform": request.headers.get("X-Device-Platform", ""),
                    "user_agent": request.META.get("HTTP_USER_AGENT", ""),
                },
            )
            try:
                device.touch()
            except Exception:  # pragma: no cover
                pass
        AuditLog.write("signup_verify", user=user, meta={"role": sess.role, "device_id": device_id})
        return resp

@extend_schema(request=LoginSerializer, responses={200: OpenApiTypes.OBJECT}, description="Login (phone+password). deviceId opsional. device_id claim refresh/access tokenlarga qo'shiladi.")
class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginThrottle]

    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        phone = normalize_phone(s.validated_data["phone"])
        password = s.validated_data["password"]

        user = User.objects.filter(phone__in=phone_lookup_variants(phone)).first()
        if not user:
            log.info("login_fail phone=%s reason=user_not_found ip=%s", phone, request.META.get('REMOTE_ADDR'))
            AuditLog.write("login_fail", meta={"phone": phone, "reason": "user_not_found", "ip": request.META.get('REMOTE_ADDR')})
            return Response({"detail": "Invalid credentials", "code": "AUTH_INVALID_CREDENTIALS"}, status=401)

        if not user.check_password(password):
            log.info("login_fail phone=%s reason=bad_password uid=%s ip=%s", phone, user.id, request.META.get('REMOTE_ADDR'))
            AuditLog.write("login_fail", user=user, meta={"phone": phone, "reason": "bad_password", "ip": request.META.get('REMOTE_ADDR')})
            return Response({"detail": "Invalid credentials", "code": "AUTH_INVALID_CREDENTIALS"}, status=401)

        device_id = s.validated_data.get("deviceId")
        tokens = jwt_pair(user, device_id)
        roles, primary_role = _compute_roles(user)
        full_name_raw = f"{user.first_name} {user.last_name}".strip()
        if not full_name_raw:
            full_name_raw = user.phone
        avatar_url = _compute_avatar_url(user, primary_role)
        body = {
            **({"accessToken": tokens["accessToken"]} if getattr(settings, "AUTH_RETURN_ACCESS_IN_BODY", True) else {}),
            **({"refreshToken": tokens["refreshToken"]} if getattr(settings, "AUTH_RETURN_REFRESH_IN_BODY", False) else {}),
            "user": {
                "id": user.id,
                "firstName": user.first_name or "",
                "lastName": user.last_name or "",
                "fullName": full_name_raw,
                "avatarUrl": avatar_url or "",
                "roles": roles,
                "primaryRole": primary_role,
                "createdAt": user.date_joined.isoformat(),
            },
        }
        resp = Response(body)
        set_auth_cookies(resp, request=request, access_token=tokens["accessToken"], refresh_token=tokens["refreshToken"])
        if device_id:
            device, _ = UserDevice.objects.update_or_create(
                user=user,
                device_id=device_id,
                defaults={
                    "platform": request.headers.get("X-Device-Platform", ""),
                    "user_agent": request.META.get("HTTP_USER_AGENT", ""),
                },
            )
            try:
                device.touch()
            except Exception:  # pragma: no cover
                pass
        log.info("login_success uid=%s phone=%s ip=%s device_id=%s", user.id, phone, request.META.get('REMOTE_ADDR'), device_id)
        AuditLog.write("login_success", user=user, meta={"ip": request.META.get('REMOTE_ADDR'), "device_id": device_id})
        return resp


@extend_schema(description="Current session user (cookie/header auth)")
class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        user = request.user
        roles, primary_role = _compute_roles(user)
        full_name_raw = f"{user.first_name} {user.last_name}".strip()
        if not full_name_raw:
            full_name_raw = getattr(user, "phone", "")
        avatar_url = _compute_avatar_url(user, primary_role)
        return Response(
            {
                "user": {
                    "id": user.id,
                    "firstName": user.first_name or "",
                    "lastName": user.last_name or "",
                    "fullName": full_name_raw,
                    "avatarUrl": avatar_url or "",
                    "roles": roles,
                    "primaryRole": primary_role,
                    "createdAt": user.date_joined.isoformat() if getattr(user, "date_joined", None) else None,
                }
            }
        )


@extend_schema(description="Logout (blacklist refresh token from cookie/body) and clear auth cookies")
class LogoutView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes: list = []

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):  # type: ignore[override]
        refresh_str = get_refresh_from_request(request)
        if not refresh_str:
            resp = Response({"ok": True})
            clear_auth_cookies(resp, request=request)
            return resp

        try:
            tok = RefreshToken(refresh_str)
            try:
                tok.blacklist()
            except Exception:  # pragma: no cover
                pass
        except Exception:
            pass

        resp = Response({"ok": True})
        clear_auth_cookies(resp, request=request)
        return resp

class DeviceSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    deviceId = serializers.CharField(source="device_id")
    platform = serializers.CharField()
    lastSeen = serializers.DateTimeField(source="last_seen")
    createdAt = serializers.DateTimeField(source="created_at")
    pushToken = serializers.CharField(source="push_token", allow_blank=True)

@extend_schema(description="Aktiv device ro'yxati")
class DeviceListView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DeviceSerializer
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        qs = request.user.devices.all().order_by('-last_seen')
        data = DeviceSerializer(qs, many=True).data
        return Response({"devices": data})

@extend_schema(description="Device patch (pushToken) yoki delete (faqat shu device refreshlarini blacklist qilish)")
class DeviceDetailView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DeviceSerializer

    def get_obj(self, request, pk: int) -> UserDevice:
        try:
            obj = UserDevice.objects.get(pk=pk)
        except UserDevice.DoesNotExist:
            raise NotFound("Device not found")
        if obj.user_id != request.user.id:
            raise PermissionDenied("Forbidden")
        return obj

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def patch(self, request, pk: int):
        obj = self.get_obj(request, pk)
        push_token = request.data.get("pushToken")
        if push_token is not None:
            obj.push_token = push_token
            obj.save(update_fields=["push_token"])
        return Response({"ok": True})

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def delete(self, request, pk: int):
        obj = self.get_obj(request, pk)
        target_device = obj.device_id
        count = 0
        for t in OutstandingToken.objects.filter(user=request.user):
            try:
                tok = RefreshToken(t.token)
                if tok.get('device_id') and tok.get('device_id') != target_device:
                    continue
                BlacklistedToken.objects.get_or_create(token=t)
                count += 1
            except Exception:  # noqa: BLE001
                continue
        obj.delete()
        AuditLog.write("device_delete", user=request.user, entity="device", entity_id=str(pk), meta={"revoked": count, "device_id": target_device})
        return Response({"revoked": count})
