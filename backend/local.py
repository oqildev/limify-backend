from .settings import *
import os

DEBUG = True
ALLOWED_HOSTS = ["*"]

# DB
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "limify"),
        "USER": os.getenv("POSTGRES_USER", "limify"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", "limify_password"),
        "HOST": os.getenv("DB_HOST", "db"),
        "PORT": os.getenv("DB_PORT", "5434"),
        "CONN_MAX_AGE": 60,
    }
}

# Cache / broker
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": os.getenv("REDIS_CACHE_URL", "redis://redis:6380/1"),
    }
}

CELERY_BROKER_URL = os.getenv("REDIS_CACHE_URL", "redis://redis:6380/1")
CELERY_RESULT_BACKEND = CELERY_BROKER_URL

# Static & media (lokal)
STATIC_URL = "/static/"
MEDIA_URL = "/media/"
STATIC_ROOT = BASE_DIR / "staticfiles_dev"
MEDIA_ROOT = BASE_DIR / "media"

# Dev-only qo‘shimchalar (xohlasangiz)
INSTALLED_APPS += ["debug_toolbar"]
MIDDLEWARE = ["debug_toolbar.middleware.DebugToolbarMiddleware", 
"whitenoise.middleware.WhiteNoiseMiddleware"] + MIDDLEWARE
INTERNAL_IPS = ["127.0.0.1"]
