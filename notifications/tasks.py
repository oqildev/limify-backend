from __future__ import annotations
from celery import shared_task
from django.utils import timezone
from .models import SmsLog
from .services.sms_provider import get_sms_provider
import logging

logger = logging.getLogger(__name__)

def _looks_like_eskiz_test_reject(resp_body: str) -> bool:
    if not resp_body:
        return False
    t = str(resp_body).lower()
    return ("для теста" in t) or ("this is test from eskiz" in t) or ("bu eskiz dan test" in t) or ("это тест от eskiz" in t)


@shared_task(bind=True, max_retries=5, default_retry_delay=3)
def send_sms_task(self, log_id: str, sms_text: str):

    log = SmsLog.objects.get(id=log_id)
    provider = get_sms_provider()

    logger.info("[OTP] send_sms_task start provider=%s to=%s", type(provider).__name__, log.to_number)

    try:
        status_code, msg_id, resp_body = provider.send(log.to_number, sms_text)
        logger.info("[OTP] provider_resp status=%s id=%s body=%s", status_code, msg_id, str(resp_body)[:500])

        if status_code == 400 and _looks_like_eskiz_test_reject(resp_body):
            test_text = "This is test from Eskiz"
            logger.info("[OTP] fallback to Eskiz test text for %s", log.to_number)
            status_code, msg_id, resp_body = provider.send(log.to_number, test_text)
            logger.info("[OTP] provider_resp (fallback) status=%s id=%s body=%s",
                        status_code, msg_id, (resp_body or "")[:500])
            
        # xavfsiz update (qaysi fieldlar bo'lsa o'sha)
        field_names = {f.name for f in log._meta.get_fields() if getattr(f, "concrete", False)}
        log.status = SmsLog.Status.SENT if 200 <= status_code < 300 else SmsLog.Status.FAILED
        updates = ["status"]

        if "provider_message_id" in field_names:
            log.provider_message_id = msg_id
            updates.append("provider_message_id")
        if "provider_status_code" in field_names:
            log.provider_status_code = status_code
            updates.append("provider_status_code")
        for cand in ("provider_response", "response", "raw_response"):
            if cand in field_names:
                setattr(log, cand, (resp_body or "")[:5000])
                updates.append(cand)
                break

        log.save(update_fields=updates)
    except Exception as e:
        logger.exception("[OTP] send_sms_task exception: %s", e)
        log.status = SmsLog.Status.FAILED
        log.save(update_fields=["status"])
        raise
