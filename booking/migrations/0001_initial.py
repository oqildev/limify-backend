from django.db import migrations, models
import django.db.models.deletion
from django.conf import settings
import uuid


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Booking',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('subject_name', models.CharField(max_length=100)),
                ('subject_slug', models.SlugField(blank=True, max_length=64, null=True)),
                ('start_at', models.DateTimeField()),
                ('end_at', models.DateTimeField()),
                ('duration_min', models.PositiveIntegerField()),
                ('price_minor_uzs', models.PositiveIntegerField()),
                ('currency', models.CharField(default='UZS', max_length=8)),
                ('status', models.CharField(choices=[('requested', 'requested'), ('pending_payment', 'pending_payment'), ('confirmed', 'confirmed'), ('in_progress', 'in_progress'), ('completed', 'completed'), ('canceled', 'canceled'), ('refunded', 'refunded')], default='requested', max_length=20)),
                ('cancel_reason', models.CharField(blank=True, choices=[('tutor_rejected', 'tutor_rejected'), ('student_canceled', 'student_canceled'), ('system_timeout', 'system_timeout'), ('no_show_student', 'no_show_student'), ('no_show_tutor', 'no_show_tutor')], max_length=32, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('student', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='student_bookings', to=settings.AUTH_USER_MODEL)),
                ('tutor', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='tutor_bookings', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'indexes': [
                    models.Index(fields=['student', 'start_at'], name='idx_bkg_student_start'),
                    models.Index(fields=['tutor', 'start_at'], name='idx_bkg_tutor_start'),
                    models.Index(fields=['status', 'start_at'], name='idx_bkg_status_start'),
                ],
            },
        ),
    ]
