from __future__ import annotations
import time
import json
import logging
from typing import Optional, Tuple
import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

TOKEN_CACHE_KEY = "eskiz:token"
TOKEN_TTL_SECS = 50 * 60  # 50 min buffer

def normalize_uz_phone(raw: str) -> str:
    # Kirishdagi +99890..., 90..., 0 90... kabi holatlarni 99890xxxxxxx ga keltiradi
    digits = "".join(ch for ch in raw if ch.isdigit())
    if digits.startswith("998") and len(digits) == 12:
        return digits
    if len(digits) == 9:  # 90xxxxxxx
        return "998" + digits
    if digits.startswith("0") and len(digits) == 10:
        return "998" + digits[1:]
    if digits.startswith("+") and digits[1:].isdigit():
        return digits[1:]
    return digits

class SmsProvider:
    def send(self, to: str, text: str) -> Tuple[int, str | None, str | None]:
        """
        Returns: (status_code, provider_message_id, response_body)
        Raise exception on transport errors (timeout, conn error...)
        """
        raise NotImplementedError

class ConsoleSmsProvider(SmsProvider):
    """Dev: konsolga chiqaradi (pulli SMS ketmasin)."""
    def send(self, to: str, text: str) -> Tuple[int, str | None, str | None]:
        logger.info("[ConsoleSms] to=%s text=%s", to, text)
        return (200, "console-message-id", '{"ok":true}')

class EskizSmsProvider(SmsProvider):
    BASE = "https://notify.eskiz.uz/api"

    def __init__(self, email: str, password: str, sender: Optional[str] = None):
        self.email = email
        self.password = password
        self.sender = sender or (getattr(settings, "SMS_FROM", None) or "4546")

    def _get_token(self) -> str:
        token = cache.get(TOKEN_CACHE_KEY)
        if token:
            return token
            # 1) JSON bilan urinib ko'ramiz
        r = requests.post(
            f"{self.BASE}/auth/login",
            json={"email": self.email, "password": self.password},
            timeout=10,
        )
        if r.status_code == 401:
            # 2) Ba'zi akkountlar form-encoded kutadi
            r2 = requests.post(
                f"{self.BASE}/auth/login",
                data={"email": self.email, "password": self.password},
                timeout=10,
            )
            try:
                r2.raise_for_status()
            except requests.HTTPError as e:
                # xatoni matni bilan ko'taramiz (debug uchun)
                raise requests.HTTPError(f"{e} :: body={r2.text}") from e
            data = r2.json()
        else:
            try:
                r.raise_for_status()
            except requests.HTTPError as e:
                raise requests.HTTPError(f"{e} :: body={r.text}") from e
            data = r.json()

        token = data.get("data", {}).get("token") or data.get("token")
        if not token:
            raise RuntimeError(f"Eskiz login ok, lekin token yo'q: body={data}")
        cache.set(TOKEN_CACHE_KEY, token, timeout=TOKEN_TTL_SECS)
        return token

    def _auth_headers(self) -> dict:
        return {"Authorization": f"Bearer {self._get_token()}"}

    def send(self, to: str, text: str) -> Tuple[int, str | None, str | None]:
        import os

        to_norm = normalize_uz_phone(to)
        TEST_MODE = bool(int(os.getenv("ESKIZ_TEST_MODE", "0")))
        if TEST_MODE:
            text = "This is test from Eskiz"
        logger.info(
            "[EskizSms] sending to=%s test_mode=%s text_len=%s", to_norm, TEST_MODE, len(text)
        )
        payload = {
            "mobile_phone": to_norm,  # 99890xxxxxxx
            "message": text,
            "from": self.sender,
        }
        headers = self._auth_headers()
        url = f"{self.BASE}/message/sms/send"
        r = requests.post(url, json=payload, headers=headers, timeout=15)
        if r.status_code == 401:
            # Token eskirgan bo‘lsa, yangilab qayta urinamiz
            cache.delete(TOKEN_CACHE_KEY)
            headers = self._auth_headers()
            r = requests.post(url, json=payload, headers=headers, timeout=15)
        # --- Auto fallback: Eskiz test account restriction (custom texts blocked) ---
        AUTO_FALLBACK = bool(int(os.getenv("ESKIZ_AUTO_TEST_FALLBACK", "1")))
        test_restr_phrase = "Для теста можно использовать только один из этих текстов"
        forced_fallback = False
        if (
            AUTO_FALLBACK
            and not TEST_MODE
            and r.status_code == 400
            and test_restr_phrase in r.text
        ):
            # Retry with allowed test phrase
            fallback_text = "This is test from Eskiz"
            payload["message"] = fallback_text
            logger.warning(
                "[EskizSms] auto-fallback engaged (test account) to=%s msg='%s'", to_norm, fallback_text
            )
            r = requests.post(url, json=payload, headers=headers, timeout=15)
            forced_fallback = True
        # HTTP xato bo‘lsa raise qilmaymiz (logga yozib qaytaramiz),
        # transport xatolarida (timeout/conn) exception ko‘tariladi — Celery retry qiladi.
        resp_text = r.text
        provider_msg_id = None
        try:
            j = r.json()
            # Eskiz javobida message_id/uuid bo‘lishi mumkin — farqqa qarab moslang:
            provider_msg_id = (
                j.get("message_id")
                or j.get("data", {}).get("message_id")
                or j.get("id")
            )
        except Exception:
            pass
        if 200 <= r.status_code < 300:
            logger.info(
                "[EskizSms] sent status=%s provider_id=%s forced_fallback=%s", r.status_code, provider_msg_id, forced_fallback
            )
        else:
            logger.warning(
                "[EskizSms] failure status=%s forced_fallback=%s body=%s", r.status_code, forced_fallback, resp_text[:300]
            )
        return (r.status_code, provider_msg_id, resp_text)

def get_sms_provider() -> SmsProvider:
    if getattr(settings, "USE_REAL_SMS", False) and settings.ESKIZ_EMAIL and settings.ESKIZ_PASSWORD:
        return EskizSmsProvider(
            email=settings.ESKIZ_EMAIL,
            password=settings.ESKIZ_PASSWORD,
            sender=getattr(settings, "ESKIZ_SENDER", None) or getattr(settings, "SMS_FROM", None),
        )
    return ConsoleSmsProvider()

def eskiz_health() -> bool:
    """Eskiz tokenini olib bo‘ladimi — minimal healthcheck."""
    try:
        provider = EskizSmsProvider(
            email=getattr(settings, "ESKIZ_EMAIL", None),
            password=getattr(settings, "ESKIZ_PASSWORD", None),
            sender=getattr(settings, "SMS_FROM", None),
        )
        token = provider._get_token()
        return bool(token)
    except Exception as e:
        logger.exception("Eskiz health failed: %s", e)
        return False
