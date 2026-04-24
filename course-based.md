You are a senior backend engineer.

Task:
Implement a course-based education system.

## Status: ✅ IMPLEMENTED (2026-01-10)

Domain rules:

- There are ONLY monthly subscription-based courses.
- courseType can be "individual" or "group".
- Individual course = maxStudents = 1 (auto-enforced).
- Group course = maxStudents >= 2.
- Hourly lessons and booking system must NOT be used.

## Implementation Summary

### Model Changes (GroupCourse):

- Added `course_type` field with choices: "individual" | "group" (default: "group")
- Updated `max_students` validator to allow min=1 (for individual courses)
- Added `is_individual` property for convenience
- Added database index `idx_gc_type_status` for course_type + status filtering

### Serializer Changes:

- `GroupCourseListSerializer`: Added `courseType`, `isIndividual` fields
- `GroupCourseCreateSerializer`: Added `courseType` field, auto-sets maxStudents=1 for individual
- `CourseSubscriptionSerializer`: Added `courseType`, `isIndividual` fields
- `CourseSessionListSerializer`: Added `courseType` field

### View Changes:

- `GroupCourseListView`: Added `type` query parameter to filter by course type
- `TutorCoursesView`: Added `type` query parameter to filter tutor's courses

### Validation:

- Individual courses: `maxStudents` and `minStudents` are auto-set to 1
- Group courses: `maxStudents` must be >= 2

### Migration:

- `0002_add_course_type.py` - Adds course_type field and updates max_students validator

---

Models to implement:

1. ✅ Course (GroupCourse with course_type)
2. ✅ Subscription (CourseSubscription)
3. ✅ CourseSession
4. ✅ SessionParticipant
5. ✅ SubscriptionPayment

Requirements:

- Tutor can create courses.
- Student can subscribe to a course.
- Monthly recurring payments.
- Sessions are auto-generated weekly based on lessonsPerWeek and durationMonths.
- Student can join sessions only if subscription is active.
- Refund rules must be implemented.
- Use transactions and service layer.
- Write serializers, views, services, permissions.
- Production-ready code only.

Deliver:

- Django models
- DRF serializers
- ViewSets
- Service layer
- Migrations
