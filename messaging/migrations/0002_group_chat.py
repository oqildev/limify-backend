from django.db import migrations, models
import django.db.models.deletion
import uuid


class Migration(migrations.Migration):

    dependencies = [
        ("courses", "0003_groupcourse_listing_enrollment_flags"),
        ("messaging", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="GroupConversation",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "course",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="group_conversation",
                        to="courses.groupcourse",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="GroupMessage",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("body", models.TextField()),
                (
                    "status",
                    models.CharField(
                        choices=[("sent", "sent"), ("delivered", "delivered"), ("read", "read")],
                        default="sent",
                        max_length=16,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "conversation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="messages",
                        to="messaging.groupconversation",
                    ),
                ),
                (
                    "sender",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="group_messages_sent",
                        to="users.user",
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="GroupParticipant",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "role",
                    models.CharField(
                        choices=[("tutor", "Tutor"), ("student", "Student")],
                        max_length=16,
                    ),
                ),
                ("joined_at", models.DateTimeField(auto_now_add=True)),
                ("is_active", models.BooleanField(default=True)),
                (
                    "conversation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="participants",
                        to="messaging.groupconversation",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="group_chat_participations",
                        to="users.user",
                    ),
                ),
            ],
        ),
        migrations.AddIndex(
            model_name="groupmessage",
            index=models.Index(fields=["conversation", "created_at"], name="idx_gmsg_conv_created"),
        ),
        migrations.AddIndex(
            model_name="groupparticipant",
            index=models.Index(fields=["conversation", "role"], name="idx_group_part_role"),
        ),
        migrations.AddIndex(
            model_name="groupparticipant",
            index=models.Index(fields=["user", "role"], name="idx_group_part_user"),
        ),
        migrations.AddConstraint(
            model_name="groupparticipant",
            constraint=models.UniqueConstraint(fields=("conversation", "user"), name="uniq_group_participant"),
        ),
    ]
