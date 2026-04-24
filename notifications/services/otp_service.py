import json, os, secrets
from typing import Tuple
from django.conf import settings
from django_redis import get_redis_connection

from authapp.services import _gen_otp_code  # sizdagi generator; mock/realga mos

OTP_TTL_SECONDS = int(getattr(settings, "OTP_TTL_SECONDS", 180))
OTP_CODE_LENGTH = int(getattr(settings, "OTP_CODE_LENGTH", 6))  # ixtiyoriy, ishlatmasangiz olib tashlashingiz mumkin
OTP_RATE_PER_MIN = int(getattr(settings, "OTP_RATE_PER_MIN", 3))
OTP_RATE_PER_HOUR = int(getattr(settings, "OTP_RATE_PER_HOUR", 10))

# normalize: sms_provider dagi funksiyani "normalize_phone" nomi bilan ishlatamiz
try:
    from sms_provider import normalize_uz_phone as normalize_phone
except Exception:
    # fallback — sms_provider bo'lmasa ham ishlashi uchun
    def normalize_phone(raw: str) -> str:
        s = (raw or "").strip()
        if s.startswith("+"):
            s = s[1:]
        d = "".join(ch for ch in s if ch.isdigit())
        if d.startswith("998") and len(d) == 12:
            return d
        if len(d) == 9:
            return "998" + d
        if d.startswith("0") and len(d) == 10:
            return "998" + d[1:]
        if d.startswith("8") and len(d) == 11:
            return "998" + d[1:]
        return d

def _redis():
    return get_redis_connection("default")

def _rate_limit_keys(phone_key: str):
    # Env prefiks — dev/prod izolyatsiya
    env = getattr(settings, "ENV", "local")
    return (
        f"{env}:rl:otp:{phone_key}:m1",
        f"{env}:rl:otp:{phone_key}:h1",
    )

def check_rate_limit(phone_raw: str) -> Tuple[bool, str, int]:
    """
    Returns: (ok, reason, retry_after_seconds)
    retry_after_seconds = 0 bo'lsa — limitdan o'tilmagan.
    """
    r = _redis()
    phone_key = normalize_phone(phone_raw)  # <-- TO'G'RILANDI (oldin _normalize_uz_phone edi)
    k_min, k_hour = _rate_limit_keys(phone_key)

    # Atomar pipeline: INCR + EXPIRE (NX)
    p = r.pipeline()
    p.incr(k_min)
    p.expire(k_min, 60, nx=True)
    p.incr(k_hour)
    p.expire(k_hour, 3600, nx=True)
    c_min, _, c_hour, _ = p.execute()

    if c_min > OTP_RATE_PER_MIN:
        ttl = r.ttl(k_min) or 0
        return False, "Too many attempts this minute", max(ttl, 0)

    if c_hour > OTP_RATE_PER_HOUR:
        ttl = r.ttl(k_hour) or 0
        return False, "Too many attempts this hour", max(ttl, 0)

    return True, "", 0

# (ixtiyoriy) Admin yoki test uchun tez tozalash
def clear_rate_limit(phone_raw: str):
    r = _redis()
    phone_key = normalize_phone(phone_raw)  # <-- TO'G'RILANDI
    k_min, k_hour = _rate_limit_keys(phone_key)
    r.delete(k_min, k_hour, f"otp:resend:{phone_key}")

def create_otp(phone: str) -> Tuple[str, str, int]:
    r = _redis()
    otp_token = secrets.token_urlsafe(16)
    code = _gen_otp_code()
    payload = {"phone": normalize_phone(phone), "code": code}
    r.setex(f"otp:{otp_token}", OTP_TTL_SECONDS, json.dumps(payload, ensure_ascii=False))
    return otp_token, code, OTP_TTL_SECONDS

def verify_otp(phone: str, otp_token: str, code: str) -> bool:
    r = _redis()
    raw = r.get(f"otp:{otp_token}")
    if not raw:
        return False
    try:
        data = json.loads(raw)
    except Exception:
        return False
    ok = (normalize_phone(phone) == data.get("phone")) and (str(code) == str(data.get("code")))
    if ok:
        r.delete(f"otp:{otp_token}")
    return ok
