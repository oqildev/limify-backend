"""Remove old booking Payment model.

Subscription payments are now handled in courses.models.SubscriptionPayment.
"""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0003_feeconfig"),
    ]

    operations = [
        migrations.DeleteModel(
            name="Payment",
        ),
    ]
