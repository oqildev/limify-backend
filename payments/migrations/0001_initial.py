from django.db import migrations, models
import django.db.models.deletion
from django.conf import settings
import uuid


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("booking", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name='Payment',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('amount_minor_uzs', models.PositiveIntegerField()),
                ('currency', models.CharField(default='UZS', max_length=8)),
                ('status', models.CharField(choices=[('pending', 'pending'), ('intent_created', 'intent_created'), ('paid', 'paid'), ('captured', 'captured'), ('settled', 'settled'), ('failed', 'failed'), ('refunded', 'refunded')], default='pending', max_length=20)),
                ('provider', models.CharField(default='mock', max_length=20)),
                ('provider_ref', models.CharField(blank=True, max_length=100, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('booking', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='payments', to='booking.booking')),
                ('student', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='student_payments', to=settings.AUTH_USER_MODEL)),
                ('tutor', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='tutor_payments', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'indexes': [
                    models.Index(fields=['tutor', 'created_at'], name='idx_pay_tutor_created'),
                    models.Index(fields=['status', 'created_at'], name='idx_pay_status_created'),
                ],
            },
        ),
    ]
