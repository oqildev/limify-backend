# Copilot instructions (limify-backend)

## Big picture

- Django + DRF monolith; “apps” are top-level Django packages (e.g. `authapp/`, `users/`, `catalog/`, `booking/`, `payments/`, `courses/`). Entrypoints: `backend/settings.py`, `backend/urls.py`, `backend/celery.py`.
- Postgres is mandatory (`DATABASE_URL` required); Redis is used for cache (`REDIS_CACHE_URL`) and Celery broker/result (`CELERY_BROKER_URL`/`CELERY_RESULT_BACKEND`).
- API surface is mostly under `/v1/...` with schema/docs via drf-spectacular: `/v1/schema/`, `/v1/docs/`, `/v1/redoc/`.

## Project conventions (important)

- **Errors**: API errors are normalized to RFC7807 `application/problem+json` via `core/problem.py` (DRF `EXCEPTION_HANDLER`). When returning controlled failures from views/services, prefer `Response({"detail": "...", "code": "SOME_CODE"}, status=...)` so the handler can build consistent `type/title/status/detail/code`.
- **Auth/JWT casing**: OTP + JWT endpoints live in `authapp/`. Tokens are camelCase keys: `accessToken`, `refreshToken`, `signupToken`. Refresh accepts either `refresh` or `refreshToken` (`TokenRefreshCamelView`). If request includes `deviceId`, tokens get a `device_id` claim.
- **SMS/OTP mode switch**: one flag `SMS_MODE=mock|real` in `backend/settings.py`. Provider selection happens in `notifications/services/sms_provider.py:get_sms_provider()`.
  - In mock mode, signup/resend responses include `otp.mockCode` (from `STATIC_OTP_CODE`) to unblock frontend testing.
- **Celery task naming**: tasks use explicit names via `@shared_task(name="...")` (see `courses/tasks.py`); `CELERY_BEAT_SCHEDULE` in `backend/settings.py` references those string names.
- **Uploads & storage**: local filesystem by default; S3 is enabled via `STORAGE_DRIVER=s3` + `AWS_*` vars. Direct upload uses a presign endpoint (`core.views.UploadPresignView`); presign TTL is `PRESIGNED_EXPIRES_SEC`.

## Dev workflow (Docker-first)

- Recommended dev compose: `docker compose -f docker-compose.dev.yml up -d --build` (web on `8001`, Postgres `5434`, Redis `6380`); services load env from `.env.docker`.
- Makefile assumes `docker compose` without `-f`; set `COMPOSE_FILE=docker-compose.dev.yml` to use Make targets.
  - `make test` runs `pytest -q` (pytest config sets `DJANGO_SETTINGS_MODULE=backend.settings`).
  - `make fmt` uses `black` + `isort`; `make lint` uses `ruff` (ruff excludes `migrations/`).
  - `make seed` populates demo data; phone/password vars are overridable in `Makefile`.

## Production gotcha

- Staticfiles are served via Whitenoise. If overriding the web container `command:` in production, keep the chain `migrate && collectstatic && gunicorn` (see `README.md`), otherwise Django admin styles may disappear.

## OpenAPI baseline

- Schema baseline is tracked in `openapi.yaml`. After changing serializers/views, regenerate with: `docker compose -f docker-compose.dev.yml exec web python manage.py spectacular --file openapi.yaml`.

## Multi-language errors (i18n)

All error messages support 3 languages (uz, ru, en) via `Accept-Language` header:

- Translations: `core/translations.py` (ERROR_MESSAGES, ERROR_TITLES dicts)
- Middleware: `core.translations.LanguageContextMiddleware` extracts language
- Usage in views:
  ```python
  from core.problem import problem
  return problem(400, "AUTH_INVALID_OTP", request=request)  # auto-translated
  ```
- Add new translations:
  ```python
  ERROR_MESSAGES["MY_ERROR"] = {"uz": "...", "ru": "...", "en": "..."}
  ```

## API Response Format

Use standard helpers from `core/response.py`:

```python
from core.response import paginated_response, list_response, item_response

# List with pagination: {"items": [...], "cursor": {...}, "hasMore": true}
return paginated_response(items=data, next_cursor=cursor, limit=20, has_more=True)

# Simple list: {"items": [...], "total": N}
return list_response(items=data, total=count)

# Single item (returns data directly)
return item_response(MySerializer(obj).data)
```
