# Project Structure

## Root Directory Layout

```
limify-backend/
├── backend/                 # Django project configuration
├── apps/                    # Additional app modules
├── core/                    # Shared utilities and middleware
├── static/                  # Static files (CSS, JS, images)
├── staticfiles/             # Collected static files for production
├── .kiro/                   # Kiro configuration and steering
├── postman/                 # API testing collections
├── status-files/            # Project documentation and status
└── image/                   # Documentation images
```

## Django Apps Structure

### Core Apps
- **users/** - User model and authentication base
- **authapp/** - Authentication endpoints (signup, login, OTP)
- **students/** - Student profiles and dashboard
- **tutors/** - Tutor profiles, availability, and resources
- **courses/** - Group courses and subscriptions
- **booking/** - Individual lesson booking (legacy)
- **catalog/** - Subjects and educational content taxonomy

### Supporting Apps
- **notifications/** - SMS, email, and push notifications
- **messaging/** - Chat system between users
- **reviews/** - Rating and review system
- **payments/** - Payment processing and transactions
- **promotions/** - Sponsored content and campaigns
- **dashboard/** - Admin dashboard functionality
- **core/** - Shared utilities, middleware, and helpers

## App Internal Structure

Each Django app follows this pattern:
```
app_name/
├── models.py              # Database models
├── serializers.py         # DRF serializers for API
├── views.py               # API endpoints and business logic
├── urls.py                # URL routing
├── admin.py               # Django admin configuration
├── apps.py                # App configuration
├── services.py            # Business logic services
├── tasks.py               # Celery background tasks
├── tests.py               # Unit tests
├── migrations/            # Database migrations
└── management/            # Custom Django commands
    └── commands/
```

## Key Configuration Files

### Backend Configuration
- **backend/settings.py** - Main Django settings with environment-based configuration
- **backend/urls.py** - Root URL configuration
- **backend/wsgi.py** - WSGI application for production
- **backend/asgi.py** - ASGI application for async features
- **backend/celery.py** - Celery configuration

### Development & Deployment
- **Dockerfile** - Multi-stage Docker build
- **docker-compose.dev.yml** - Development environment
- **docker-compose.prod.yml** - Production environment
- **requirements.txt** - Python dependencies
- **pyproject.toml** - Ruff configuration and project metadata

### Quality & Testing
- **pytest.ini** - Pytest configuration
- **mypy.ini** - Type checking configuration
- **.pre-commit-config.yaml** - Pre-commit hooks
- **conftest.py** - Pytest fixtures and configuration

## API Structure

### URL Patterns
```
/v1/auth/                  # Authentication endpoints
/v1/students/              # Student-specific endpoints
/v1/tutors/                # Tutor-specific endpoints
/v1/courses/               # Course management
/v1/bookings/              # Lesson bookings
/v1/catalog/               # Subject catalog
/v1/reviews/               # Reviews and ratings
/v1/notifications/         # Notification management
/v1/messaging/             # Chat functionality
/v1/payments/              # Payment processing
/v1/promotions/            # Promotional content
/v1/uploads/               # File upload endpoints
/v1/admin/                 # Admin-only endpoints
/v1/me/                    # User-specific endpoints
/v1/docs/                  # API documentation (Swagger)
/v1/healthz                # Health check endpoint
```

## Database Models

### User Management
- **User** (users) - Base user model with roles
- **UserDevice** - Device registration for push notifications
- **StudentProfile** - Student-specific data
- **TutorProfile** - Tutor-specific data and settings

### Course System
- **GroupCourse** - Course definitions
- **CourseSubscription** - Student enrollments
- **CourseSession** - Individual class sessions
- **CourseSchedule** - Recurring schedule patterns

### Booking & Availability
- **TutorAvailabilityRule** - Weekly availability windows
- **TutorAvailabilityException** - Date-specific overrides
- **TutorTimeOff** - Vacation and break periods

### Content & Reviews
- **Review** - Student feedback on tutors/courses
- **ReviewReply** - Tutor responses to reviews
- **TutorResource** - Educational materials
- **PromoCreative** - Promotional content

## File Organization Conventions

### Naming Patterns
- **Models**: PascalCase (e.g., `TutorProfile`, `CourseSession`)
- **Serializers**: PascalCase with suffix (e.g., `TutorProfileSerializer`)
- **Views**: PascalCase with suffix (e.g., `TutorListView`)
- **URLs**: kebab-case (e.g., `/tutors/me/availability`)
- **Files**: snake_case (e.g., `tutor_availability.py`)

### Import Organization
```python
# Standard library imports
import os
from datetime import datetime

# Third-party imports
from django.db import models
from rest_framework import serializers

# Local imports
from core.models import BaseModel
from .models import TutorProfile
```

### Response Format Standards
- **List responses**: Use paginated format with `items`, `cursor`, `total`
- **Error responses**: RFC 7807 Problem Details format
- **Localization**: Support uz/ru/en via Accept-Language header
- **Field naming**: camelCase in API, snake_case in database