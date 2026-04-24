def get_student_timezone(student_profile) -> str:
    """
    Get student's timezone. Returns 'UTC' if not set.
    """
    if hasattr(student_profile, 'timezone') and student_profile.timezone:
        return student_profile.timezone
    # For now, default to UTC. In future, could use location field to guess timezone
    return "UTC"
