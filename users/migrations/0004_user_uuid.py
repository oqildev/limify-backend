from django.db import migrations, models
import uuid


def _backfill_user_uuid(apps, schema_editor):
    User = apps.get_model("users", "User")
    for user in User.objects.filter(uuid__isnull=True).only("id"):
        user.uuid = uuid.uuid4()
        user.save(update_fields=["uuid"])


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0003_user_uniq_user_email_ci"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="uuid",
            field=models.UUIDField(null=True, editable=False, db_index=True),
        ),
        migrations.RunPython(_backfill_user_uuid, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="user",
            name="uuid",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True, db_index=True),
        ),
    ]
