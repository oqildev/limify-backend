# ---- Base ----
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    POETRY_VIRTUALENVS_CREATE=false
# system deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential gcc libpq-dev curl git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app

# ---- Deps layer ----
FROM base AS deps
ARG INSTALL_DEV=false
COPY pyproject.toml poetry.lock* requirements.txt* requirements-dev.txt* /app/
RUN if [ "$INSTALL_DEV" = "true" ] && [ -f requirements-dev.txt ]; then pip install -r requirements-dev.txt; \
    elif [ -f requirements.txt ]; then pip install -r requirements.txt; \
    elif [ -f pyproject.toml ]; then pip install poetry && poetry export -f requirements.txt --output reqs.txt --without-hashes && pip install -r reqs.txt; \
    else echo "No requirements found!" && exit 1; fi

# ---- App layer ----
FROM base AS app
# non-root user
RUN useradd -m appuser
WORKDIR /app

# copy installed deps
COPY --from=deps /usr/local/lib/python3.12 /usr/local/lib/python3.12
COPY --from=deps /usr/local/bin /usr/local/bin

# app code
COPY . /app

# static/media dirs & permissions
RUN mkdir -p /app/staticfiles /app/media && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Healthcheck is defined in docker-compose per service.
# This image is used for web/worker/beat, so an image-level HTTP healthcheck
# would incorrectly mark worker/beat as unhealthy.

# Busybox sh mavjud, bash’ga tayanmaymiz
SHELL ["/bin/sh","-c"]

# Entrypoint (prod): migrate + collectstatic + gunicorn
# ... yuqorisi o‘zgarmaydi

# SHELL ixtiyoriy: agar tepada qo‘ymasangiz ham quyidagi CMD ishlaydi
# SHELL ["/bin/sh","-c"]

CMD ["sh","-c","python manage.py migrate --noinput && python manage.py collectstatic --noinput && gunicorn backend.wsgi:application --bind 0.0.0.0:8000 --workers ${WEB_CONCURRENCY:-1} --threads ${WEB_THREADS:-2} --timeout 60"]
