from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("tutors", "0014_tutorprofile_education_items_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="TutorKycDocument",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("doc_id", models.CharField(max_length=64)),
                ("key", models.TextField()),
                ("filename", models.CharField(blank=True, max_length=255)),
                ("content_type", models.CharField(blank=True, max_length=120)),
                ("size_bytes", models.BigIntegerField(default=0)),
                ("status", models.CharField(choices=[("pending", "pending"), ("verified", "verified"), ("rejected", "rejected")], default="pending", max_length=16)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "tutor",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="kyc_documents", to="tutors.tutorprofile"),
                ),
            ],
            options={
                "indexes": [
                    models.Index(fields=["tutor", "created_at"], name="idx_kyc_tutor_created"),
                    models.Index(fields=["tutor", "status"], name="idx_kyc_tutor_status"),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="tutorkycdocument",
            constraint=models.UniqueConstraint(fields=("tutor", "doc_id"), name="uniq_tutor_kyc_doc"),
        ),
    ]
