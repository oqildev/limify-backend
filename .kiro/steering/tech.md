# Technology Stack

## Backend Framework
- **Django 5.1.5** - Main web framework
- **Django REST Framework 3.15.2** - API development
- **Python 3.12** - Programming language

## Database & Caching
- **PostgreSQL** - Primary database with SSL support
- **Redis** - Caching and Celery broker/backend
- **django-redis** - Redis cache integration

## Authentication & Security
- **JWT (Simple JWT)** - Token-based authentication
- **Cookie-based auth** - Cross-subdomain SSO support
- **CORS** - Cross-origin resource sharing
- **CSRF protection** - Built-in Django security

## Background Tasks
- **Celery** - Asynchronous task processing
- **Celery Beat** - Periodic task scheduling
- Automated tasks: session generation, payment processing, notifications

## File Storage
- **Local storage** (development)
- **AWS S3** (production) with django-storages
- **Whitenoise** - Static file serving
- **Presigned URLs** - Secure file uploads

## External Integrations
- **Eskiz SMS** - SMS/OTP provider (Uzbekistan)
- **FreedomPay** - Payment processing
- **Jitsi** - Video conferencing with JWT tokens
- **AWS S3** - File storage and CDN

## Development Tools
- **Docker & Docker Compose** - Containerization
- **Ruff** - Code linting and formatting
- **MyPy** - Type checking
- **Pre-commit hooks** - Code quality enforcement

## API Documentation
- **drf-spectacular** - OpenAPI schema generation
- **Swagger UI** - Interactive API documentation

## Common Commands

### Development Setup
```bash
# Start all services
docker compose -f docker-compose.dev.yml up -d --build

# Database migrations
docker compose -f docker-compose.dev.yml exec web python manage.py migrate

# Create superuser
docker compose -f docker-compose.dev.yml exec web python manage.py createsuperuser

# Generate demo data
docker compose -f docker-compose.dev.yml exec web python manage.py seed_full_demo --reset --password Passw0rd!
```

### Testing & Quality
```bash
# Run tests
docker compose -f docker-compose.dev.yml exec web python manage.py test

# Code formatting
ruff format .

# Linting
ruff check .

# Type checking
mypy .
```

### Production Deployment
```bash
# Production build
docker compose -f docker-compose.prod.yml up -d

# Collect static files
docker compose -f docker-compose.prod.yml exec web python manage.py collectstatic --noinput

# Database migration
docker compose -f docker-compose.prod.yml exec web python manage.py migrate
```

### Monitoring & Debugging
```bash
# View logs
docker compose -f docker-compose.dev.yml logs -f web
docker compose -f docker-compose.dev.yml logs -f worker
docker compose -f docker-compose.dev.yml logs -f beat

# Health check
curl http://localhost:8001/v1/healthz

# API documentation
http://localhost:8001/v1/docs/
```

## Environment Configuration

### SMS/OTP Modes
- **Mock mode**: `SMS_MODE=mock` (development)
- **Real mode**: `SMS_MODE=real` (production with Eskiz)

### Storage Modes
- **Local**: `STORAGE_DRIVER=local` (development)
- **S3**: `STORAGE_DRIVER=s3` (production)

### Key Environment Variables
- `DATABASE_URL` - PostgreSQL connection string
- `REDIS_CACHE_URL` - Redis connection for caching
- `CELERY_BROKER_URL` - Redis connection for Celery
- `SECRET_KEY` - Django secret key
- `AWS_S3_BUCKET` - S3 bucket name
- `ESKIZ_EMAIL`, `ESKIZ_PASSWORD` - SMS provider credentials
- `JITSI_DOMAIN`, `JITSI_JWT_SECRET` - Video conferencing setup