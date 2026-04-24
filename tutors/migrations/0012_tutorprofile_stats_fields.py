from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tutors", "0011_tutortimeoff"),
    ]

    operations = [
        migrations.AddField(
            model_name="tutorprofile",
            name="rating",
            field=models.DecimalField(default=0, max_digits=3, decimal_places=2),
        ),
        migrations.AddField(
            model_name="tutorprofile",
            name="reviews_count",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="tutorprofile",
            name="students_count",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="tutorprofile",
            name="lessons_count",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddIndex(
            model_name="tutorprofile",
            index=models.Index(fields=["status", "created_at"], name="idx_tp_status_created"),
        ),
        migrations.AddIndex(
            model_name="tutorprofile",
            index=models.Index(fields=["rating"], name="idx_tp_rating"),
        ),
    ]
