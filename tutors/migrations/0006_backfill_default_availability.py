from django.db import migrations
from datetime import time


def backfill_default(apps, schema_editor):
    TutorProfile = apps.get_model('tutors', 'TutorProfile')
    TutorAvailabilitySettings = apps.get_model('tutors', 'TutorAvailabilitySettings')
    TutorAvailabilityDay = apps.get_model('tutors', 'TutorAvailabilityDay')
    TutorAvailabilityRule = apps.get_model('tutors', 'TutorAvailabilityRule')
    for tp in TutorProfile.objects.all():
        TutorAvailabilitySettings.objects.get_or_create(
            tutor=tp,
            defaults={
                'min_advance_hours': 24,
                'max_advance_days': 30,
                'default_lesson_duration': 60,
                'break_between_minutes': 5,
            }
        )
        for wd in range(7):
            TutorAvailabilityDay.objects.get_or_create(tutor=tp, weekday=wd, defaults={'active': True})
            # only set a default 09:00–17:00 window if none exists
            if not TutorAvailabilityRule.objects.filter(tutor=tp, weekday=wd).exists():
                TutorAvailabilityRule.objects.create(
                    tutor=tp, weekday=wd, start_time=time(9, 0), end_time=time(17, 0)
                )


class Migration(migrations.Migration):
    dependencies = [
        ('tutors', '0005_tutoravailabilitysettings_tutorquicksettings_and_more'),
    ]

    operations = [
        migrations.RunPython(backfill_default, migrations.RunPython.noop),
    ]
