import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="IssueAiTask",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("owner_id", models.PositiveBigIntegerField(db_index=True)),
                ("observation", models.CharField(max_length=300)),
                ("status", models.CharField(default="queued", max_length=12)),
                ("result", models.JSONField(default=dict)),
                ("error", models.CharField(blank=True, max_length=48)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("started_at", models.DateTimeField(null=True)),
            ],
        ),
    ]
