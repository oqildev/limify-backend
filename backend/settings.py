from __future__ import annotations

import os, boto3
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse
import dj_database_url
from dotenv import load_dotenv
from botocore.client import Config

# --- Base (override yoqilgan!)
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")                        # fallback
load_dotenv(BASE_DIR / ".env.local", override=True)  
# --- Helpers
def env_str(key: str, default: str = "") -> str:
    return os.getenv(key, default)

def env_bool(key: str, default: bool = False) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.lower() in {"1", "true", "yes", "on"}

def env_int(key: str, default: int) -> int:
    val = os.getenv(key)
    try:
        return int(val) if val is not None else default
    except ValueError:
        return default

def env_list(key: str, default: str = "") -> list[str]:
    raw = os.getenv(key, default)
    return [x.strip() for x in raw.split(",") if x.strip()]


def env_hosts(key: str, default: str = "") -> list[str]:
    """Parse ALLOWED_HOSTS-like values.

    Accepts either plain hosts (example.com, 127.0.0.1) or full URLs
    (https://example.com:8443/path) and normalizes them to hostnames.
    """

    items = env_list(key, default)
    out: list[str] = []
    for item in items:
        host = item
        if "://" in host:
            parsed = urlparse(host)
            host = parsed.hostname or ""
        # Allow raw host:port
        if host and host.count(":") == 1 and "/" not in host:
            host = host.split(":", 1)[0]
        host = host.strip()
        if host:
            out.append(host)
    # de-dup, keep order
    seen: set[str] = set()
    uniq: list[str] = []
    for h in out:
        if h not in seen:
            seen.add(h)
            uniq.append(h)
    return uniq

# --- Env
ENV = env_str("ENV", "local")
DEBUG = env_bool("DEBUG", ENV == "local")
SECRET_KEY = env_str("SECRET_KEY", "dev-only-insecure-secret-key")

# Prod uchun qat'iy tavsiya:
if ENV in {"production", "staging", "prod"} and SECRET_KEY.startswith("dev-only"):
    raise RuntimeError("SECRET_KEY must be set in production!")

# === ONE-FLAG SWITCH ===
# 'real' => Eskiz, 'mock' => Console (tarmoqqa chiqmaydi)
SMS_MODE = env_str("SMS_MODE", "mock").lower()
USE_REAL_SMS = (SMS_MODE == "real")

# Kanonik providerlar – kodning boshqa joylari xotirjam ishlasin
OTP_PROVIDER = "eskiz" if USE_REAL_SMS else "console"
SMS_PROVIDER = OTP_PROVIDER

# Eskiz kredensiallari
ESKIZ_EMAIL = env_str("ESKIZ_EMAIL", "")
ESKIZ_PASSWORD = env_str("ESKIZ_PASSWORD", "")
ESKIZ_SENDER = env_str("ESKIZ_SENDER", env_str("SMS_FROM", "4546"))

ALLOWED_HOSTS = env_hosts("ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "http://localhost,http://127.0.0.1")
# Frontend dev servers commonly run on 3000 or 8080.
CORS_ALLOWED_ORIGINS = env_list(
    "CORS_ALLOWED_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8080,http://127.0.0.1:8080",
)
CORS_ALLOW_CREDENTIALS = True
USE_X_FORWARDED_HOST = env_bool("USE_X_FORWARDED_HOST", ENV in {"staging", "production", "prod"})

# --- Storage / S3-CDN
STORAGE_DRIVER = env_str("STORAGE_DRIVER", "local")  # local | s3
AWS_REGION = os.getenv("AWS_REGION") or os.getenv("AWS_S3_REGION", "eu-north-1")
AWS_S3_BUCKET = os.getenv("AWS_S3_BUCKET") or os.getenv("AWS_STORAGE_BUCKET_NAME")
AWS_S3_CUSTOM_DOMAIN = os.getenv("AWS_S3_CUSTOM_DOMAIN", "")  # e.g., cdn.limify.uz
AWS_SSE = os.getenv("AWS_SSE", "")  # e.g., AES256
PRESIGNED_EXPIRES_SEC = env_int("PRESIGNED_EXPIRES_SEC", 600)
UPLOAD_MAX_SIZE_MB = env_int("UPLOAD_MAX_SIZE_MB", 200)

if AWS_S3_BUCKET:
    s3_client = boto3.client(
        "s3",
        region_name=AWS_REGION,
        config=Config(signature_version="s3v4"),  # presign URL uchun
    )
else:
    s3_client = None

# --- Apps
INSTALLED_APPS = [
    # Django core
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",

    # 3rd party
    "rest_framework",
    "drf_spectacular",
    "corsheaders",
    "rest_framework_simplejwt.token_blacklist",

    # local apps
    "users", 
    "authapp",
    "notifications",
    "catalog",
    "students",
    "tutors",
    "dashboard",
    "booking",
    "payments",
    "reviews",
    "messaging",
    "courses",
    "promotions",
]

AUTH_USER_MODEL = "users.User"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # faqat bitta joyda
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "core.translations.LanguageContextMiddleware",  # Accept-Language support
    "core.problem.ProblemResponseMiddleware",  # Force RFC7807 shape for API errors
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "backend.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "backend.wsgi.application"

# --- Database (ENV-based)

DATABASE_URL = env_str("DATABASE_URL", "")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set (PostgreSQL required)")

DB_SSL_REQUIRE = env_bool("DB_SSL", ENV in {"staging", "production", "prod"})

DATABASES = {
    "default": dj_database_url.parse(
        DATABASE_URL,
        conn_max_age=600,
        ssl_require=DB_SSL_REQUIRE,  # RDS uchun majburiy SSL
    )
}

# --- Redis / Cache / Celery
# Dev: redis://redis:6379/N  |  Prod (Redis OSS TLS, cluster): rediss://HOST:6379
REDIS_CACHE_URL = env_str("REDIS_CACHE_URL", "redis://redis:6379/2")
REDIS_KEY_PREFIX = env_str("REDIS_KEY_PREFIX", "limify")
CACHE_HASH_TAG = env_str("CACHE_HASH_TAG", "limify-cache")
CACHE_KEY_PREFIX = env_str("CACHE_KEY_PREFIX", f"{REDIS_KEY_PREFIX}:cache")
if "{" not in CACHE_KEY_PREFIX and "}" not in CACHE_KEY_PREFIX:
    # Force single hash slot for Redis cluster MGET (cache.get_many)
    CACHE_KEY_PREFIX = f"{{{CACHE_HASH_TAG}}}:{CACHE_KEY_PREFIX}"
CELERY_KEY_PREFIX = env_str("CELERY_KEY_PREFIX", f"{REDIS_KEY_PREFIX}:celery")

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_CACHE_URL,
        "KEY_PREFIX": CACHE_KEY_PREFIX,
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "IGNORE_EXCEPTIONS": True,
            "SOCKET_CONNECT_TIMEOUT": 5,
            "SOCKET_TIMEOUT": 5,
        },
    }
}

CELERY_BROKER_URL = env_str("CELERY_BROKER_URL", "redis://redis:6379/0")
CELERY_RESULT_BACKEND = env_str("CELERY_RESULT_BACKEND", CELERY_BROKER_URL)
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_BROKER_TRANSPORT_OPTIONS = {"global_keyprefix": f"{CELERY_KEY_PREFIX}:"}
CELERY_RESULT_BACKEND_TRANSPORT_OPTIONS = {"global_keyprefix": f"{CELERY_KEY_PREFIX}:"}

# Auto-enable SSL for Celery when using rediss:// (AWS ElastiCache Redis OSS TLS)
if CELERY_BROKER_URL.startswith("rediss://"):
    import ssl
    _celery_ssl = {"ssl_cert_reqs": ssl.CERT_REQUIRED}
    CELERY_BROKER_USE_SSL = _celery_ssl
    CELERY_REDIS_BACKEND_USE_SSL = _celery_ssl

if env_bool("CELERY_EAGER", False):
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True

# --- Celery Beat Schedule (for periodic tasks)
from celery.schedules import crontab

CELERY_BEAT_SCHEDULE = {
    # Session generation - run on 1st of each month at 00:05
    "generate-monthly-sessions": {
        "task": "courses.generate_monthly_sessions",
        "schedule": crontab(minute=5, hour=0, day_of_month=1),
    },
    # Subscription renewals - run daily at 06:00
    "process-subscription-renewals": {
        "task": "courses.process_subscription_renewals",
        "schedule": crontab(minute=0, hour=6),
    },
    # Check overdue payments - run daily at 09:00
    "check-overdue-payments": {
        "task": "courses.check_overdue_payments",
        "schedule": crontab(minute=0, hour=9),
    },
    # Expire subscriptions - run daily at 00:30
    "expire-subscriptions": {
        "task": "courses.expire_subscriptions",
        "schedule": crontab(minute=30, hour=0),
    },
    # Complete finished courses - run daily at 01:00
    "complete-finished-courses": {
        "task": "courses.complete_finished_courses",
        "schedule": crontab(minute=0, hour=1),
    },
    # Session reminders - run every hour at :00
    "send-session-reminders": {
        "task": "courses.send_session_reminders",
        "schedule": crontab(minute=0),
    },
    # Payment reminders - run daily at 10:00
    "send-payment-reminders": {
        "task": "courses.send_payment_reminders",
        "schedule": crontab(minute=0, hour=10),
    },
    # Auto-start sessions - run every 5 minutes
    "auto-start-sessions": {
        "task": "courses.auto_start_sessions",
        "schedule": crontab(minute="*/5"),
    },
    # Auto-complete sessions - run every 15 minutes
    "auto-complete-sessions": {
        "task": "courses.auto_complete_sessions",
        "schedule": crontab(minute="*/15"),
    },
}

# --- Password validators
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- I18n / TZ
LANGUAGE_CODE = env_str("LANGUAGE_CODE", "en-us")
TIME_ZONE = env_str("TIME_ZONE", "UTC")
USE_I18N = True
USE_TZ = True

# --- Static & Media
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

if ENV in {"staging", "production", "prod"}:
    STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"
else:
    STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"

# django-storages S3 integration (only if explicitly enabled)
if STORAGE_DRIVER == "s3":
    DEFAULT_FILE_STORAGE = "storages.backends.s3boto3.S3Boto3Storage"
    AWS_STORAGE_BUCKET_NAME = AWS_S3_BUCKET
    AWS_S3_REGION_NAME = AWS_REGION
    AWS_S3_SIGNATURE_VERSION = "s3v4"
    AWS_S3_FILE_OVERWRITE = False
    AWS_DEFAULT_ACL = None
    if AWS_S3_CUSTOM_DOMAIN:
        AWS_S3_CUSTOM_DOMAIN = AWS_S3_CUSTOM_DOMAIN
        # For places in code using CDN base directly
        ASSETS_CDN_BASE = f"https://{AWS_S3_CUSTOM_DOMAIN}"
    else:
        ASSETS_CDN_BASE = env_str("ASSETS_CDN_BASE", "https://cdn.example.com")
else:
    ASSETS_CDN_BASE = env_str("ASSETS_CDN_BASE", "https://cdn.example.com")

# --- DRF & JWT
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ("core.authentication.CookieJWTAuthentication",),
    "DEFAULT_THROTTLE_RATES": {
        "signup_phone": "5/min",
        "signup_ip": "20/min",
        "login": "10/min",  # phone-based login attempts
        "tutor_profile_patch": "30/min",
        "tutor_asset_post": "10/hour",
        "uploads_presign": "30/min",
        "availability_write": "20/min",
        "exceptions_write": "30/min",
        "quick_settings_write": "30/min",
        "booking_action": "30/min",
    },
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.CursorPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "core.problem.problem_exception_handler",
}

# --- Auth cookies (SSO across subdomains)
# If you host multiple frontends like limify.uz and dashboard.limify.uz,
# set AUTH_COOKIE_DOMAIN=.limify.uz in env to share cookies across subdomains.
AUTH_ACCESS_COOKIE_NAME = env_str("AUTH_ACCESS_COOKIE_NAME", "access_token")
AUTH_REFRESH_COOKIE_NAME = env_str("AUTH_REFRESH_COOKIE_NAME", "refresh_token")
AUTH_COOKIE_DOMAIN = env_str("AUTH_COOKIE_DOMAIN", "")  # e.g. .limify.uz
AUTH_COOKIE_PATH = env_str("AUTH_COOKIE_PATH", "/")

# SameSite=Lax is the recommended default for subdomain SSO.
# If you explicitly set SameSite=None, it requires Secure=True in modern browsers.
# In local dev (http), we auto-fallback None -> Lax.
AUTH_COOKIE_SECURE = env_bool("AUTH_COOKIE_SECURE", ENV in {"staging", "production", "prod"})
AUTH_COOKIE_SAMESITE = env_str("AUTH_COOKIE_SAMESITE", "Lax")  # None|Lax|Strict

# If True, endpoints will also include tokens in JSON body (legacy clients).
# Recommended: keep refresh token out of body in browser flows.
AUTH_RETURN_REFRESH_IN_BODY = env_bool("AUTH_RETURN_REFRESH_IN_BODY", True)
AUTH_RETURN_ACCESS_IN_BODY = env_bool("AUTH_RETURN_ACCESS_IN_BODY", True)

ACCESS_MIN = env_int("ACCESS_TOKEN_LIFETIME_MIN", 60)
REFRESH_DAYS = env_int("REFRESH_TOKEN_LIFETIME_DAYS", 14)

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=ACCESS_MIN),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=REFRESH_DAYS),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_TOKEN_CLASSES": ("rest_framework_simplejwt.tokens.AccessToken",),
}

# --- Jitsi (self-hosted) / JWT
# We issue a separate JWT for Jitsi room access.
# Expected envs (per your infra):
#   JWT_APP_ID=limify
#   JWT_APP_SECRET=...
#   JWT_ACCEPTED_ISSUERS=limify
#   JWT_ACCEPTED_AUDIENCES=jitsi
JITSI_DOMAIN = env_str("JITSI_DOMAIN", env_str("JITSI_HOST", "meet.limify.uz"))
JITSI_JWT_ISSUER = env_str("JWT_ACCEPTED_ISSUERS", env_str("JWT_APP_ID", "limify"))
JITSI_JWT_AUDIENCE = env_str("JWT_ACCEPTED_AUDIENCES", "jitsi")
JITSI_JWT_SECRET = env_str("JWT_APP_SECRET", "")

# Token expiry: session end + buffer hours (default 2h)
JITSI_JWT_BUFFER_HOURS = env_int("JITSI_JWT_BUFFER_HOURS", 2)

# --- drf-spectacular
SPECTACULAR_SETTINGS = {
    "TITLE": "Limify API",
    "DESCRIPTION": "Limify platforma uchun REST API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

# --- Email / SMTP
EMAIL_BACKEND = env_str("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = env_str("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = env_int("EMAIL_PORT", 587)
EMAIL_HOST_USER = env_str("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env_str("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)
DEFAULT_FROM_EMAIL = env_str("DEFAULT_FROM_EMAIL", "Limify <noreply@limify.uz>")

# --- Security (prod/staging)
if ENV in {"staging", "production", "prod"}:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

# --- Optional: custom user modeli bo‘lsa, yoqing
# AUTH_USER_MODEL = "authapp.User"

APPEND_SLASH = True

# --- ONE-FLAG SWITCH: SMS
SMS_MODE = env_str("SMS_MODE", "mock").lower()
USE_REAL_SMS = (SMS_MODE == "real")

OTP_PROVIDER = "eskiz" if USE_REAL_SMS else "console"
SMS_PROVIDER = OTP_PROVIDER

ESKIZ_EMAIL = env_str("ESKIZ_EMAIL", "")
ESKIZ_PASSWORD = env_str("ESKIZ_PASSWORD", "")
ESKIZ_SENDER = env_str("ESKIZ_SENDER", env_str("SMS_FROM", "4546"))

# --- Business: Fees & pricing
# Default 5%, override via env PLATFORM_FEE_PERCENT
PLATFORM_FEE_PERCENT = env_int("PLATFORM_FEE_PERCENT", 5)

# --- Lessons pricing defaults (used for Tutor Details UI)
# Trial and regular lesson duration (minutes)
TRIAL_MINUTES = env_int("TRIAL_MINUTES", 30)
REGULAR_MINUTES = env_int("REGULAR_MINUTES", 60)
# Package discounts for 5/10/20 lessons respectively (percent)
PACKAGE_DISCOUNT_5 = env_int("PACKAGE_DISCOUNT_5", 7)
PACKAGE_DISCOUNT_10 = env_int("PACKAGE_DISCOUNT_10", 10)
PACKAGE_DISCOUNT_20 = env_int("PACKAGE_DISCOUNT_20", 20)

# --- OTP
OTP_LENGTH = int(os.getenv("OTP_LENGTH", 6))
OTP_TTL_SECONDS = int(os.getenv("OTP_TTL_SECONDS", 180))
OTP_RESEND_COOLDOWN = int(os.getenv("OTP_RESEND_COOLDOWN", 60))
OTP_MAX_TRIES = int(os.getenv("OTP_MAX_TRIES", 5))
OTP_HOURLY_LIMIT = int(os.getenv("OTP_HOURLY_LIMIT", 10))
STATIC_OTP_CODE = env_str("STATIC_OTP_CODE", "123456")  # mock rejimda ishlatiladi

FREEDOMPAY_CHECKOUT_BASE_URL = env_str("FREEDOMPAY_CHECKOUT_BASE_URL", "https://pay.freedom.example/checkout")