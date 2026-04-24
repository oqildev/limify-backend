from django.db import migrations, models
import django.conf
import django.db.models.deletion

class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ('authapp', '0003_otpsendlog'),  # assuming user model in authapp or default auth
        ('auth', '0012_alter_user_first_name_max_length'),  # fallback for default auth
    ]

    operations = [
        migrations.CreateModel(
            name='StudentProfile',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('first_name', models.CharField(blank=True, max_length=60)),
                ('last_name', models.CharField(blank=True, max_length=60)),
                ('birth_date', models.DateField(blank=True, null=True)),
                ('location', models.CharField(blank=True, max_length=120)),
                ('goals', models.TextField(blank=True)),
                ('level', models.CharField(blank=True, choices=[('beginner', 'Beginner'), ('elementary', 'Elementary'), ('intermediate', 'Intermediate'), ('advanced', 'Advanced'), ('expert', 'Expert')], max_length=20)),
                ('subject_slugs', models.JSONField(default=list)),
                ('status', models.CharField(default='draft', max_length=16)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='student_profile', to=django.conf.settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
