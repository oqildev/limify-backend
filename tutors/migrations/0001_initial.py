from django.db import migrations, models
import django.db.models.deletion
from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='TutorProfile',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('first_name', models.CharField(blank=True, max_length=60)),
                ('last_name', models.CharField(blank=True, max_length=60)),
                ('email', models.EmailField(blank=True, max_length=254)),
                ('bio', models.TextField(blank=True)),
                ('timezone', models.CharField(default='Asia/Tashkent', max_length=64)),
                ('experience_years', models.CharField(blank=True, choices=[('<1', '<1'), ('1-2', '1-2'), ('3-5', '3-5'), ('6-10', '6-10'), ('10+', '10+')], max_length=5)),
                ('languages', ArrayField(base_field=models.CharField(max_length=8), blank=True, default=list, size=None)),
                ('subject_slugs', ArrayField(base_field=models.CharField(max_length=64), blank=True, default=list, size=None)),
                ('hourly_rate_uzs', models.PositiveIntegerField(blank=True, null=True)),
                ('education', models.TextField(blank=True)),
                ('cert_tags', ArrayField(base_field=models.CharField(max_length=64), blank=True, default=list, size=None)),
                ('experience_details', models.TextField(blank=True)),
                ('recommendations', models.TextField(blank=True)),
                ('has_online_experience', models.BooleanField(default=False)),
                ('status', models.CharField(choices=[('draft', 'draft'), ('under_review', 'under_review'), ('approved', 'approved'), ('rejected', 'rejected')], default='draft', max_length=16)),
                ('kyc_status', models.CharField(choices=[('not_required', 'not_required'), ('pending', 'pending'), ('verified', 'verified'), ('rejected', 'rejected')], default='not_required', max_length=16)),
                ('reject_reason', models.TextField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='tutor_profile', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'indexes': [
                    GinIndex(fields=['languages'], name='tutors_tutorprofile_languages_gin'),
                    GinIndex(fields=['subject_slugs'], name='tutors_tutorprofile_subject_slugs_gin'),
                ],
            },
        ),
        migrations.CreateModel(
            name='TutorAvailabilityRule',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('weekday', models.PositiveSmallIntegerField()),
                ('start_time', models.TimeField()),
                ('end_time', models.TimeField()),
                ('tutor', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='rules', to='tutors.tutorprofile')),
            ],
            options={
                'indexes': [models.Index(fields=['tutor', 'weekday'], name='tutors_tut_tutor_i_1a5583_idx')],
            },
        ),
        migrations.CreateModel(
            name='TutorAvailabilityException',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('date', models.DateField()),
                ('is_open', models.BooleanField(default=False)),
                ('start_time', models.TimeField(blank=True, null=True)),
                ('end_time', models.TimeField(blank=True, null=True)),
                ('tutor', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='exceptions', to='tutors.tutorprofile')),
            ],
            options={
                'indexes': [models.Index(fields=['tutor', 'date'], name='tutors_tut_tutor_i_fe8182_idx')],
            },
        ),
        migrations.AddConstraint(
            model_name='tutorprofile',
            constraint=models.UniqueConstraint(fields=('user',), name='uniq_tutor_user'),
        ),
        migrations.AddConstraint(
            model_name='tutoravailabilityrule',
            constraint=models.CheckConstraint(check=models.Q(('weekday__gte', 0), ('weekday__lte', 6)), name='ck_weekday_range'),
        ),
        migrations.AddConstraint(
            model_name='tutoravailabilityrule',
            constraint=models.CheckConstraint(check=models.Q(models.Q(('end_time__gt', models.F('start_time')))), name='ck_rule_time'),
        ),
        migrations.AddConstraint(
            model_name='tutoravailabilityexception',
            constraint=models.CheckConstraint(check=~models.Q(('is_open', False), ('start_time__isnull', False), ('end_time__isnull', True)), name='ck_exc_close_start_end'),
        ),
        migrations.AddConstraint(
            model_name='tutoravailabilityexception',
            constraint=models.CheckConstraint(check=~models.Q(('is_open', True), ('start_time__isnull', True)), name='ck_exc_open_requires_range'),
        ),
        migrations.AddConstraint(
            model_name='tutoravailabilityexception',
            constraint=models.CheckConstraint(check=~models.Q(('end_time__isnull', False)) | models.Q(('start_time__isnull', True)), name='ck_exc_end_with_start'),
        ),
    ]
