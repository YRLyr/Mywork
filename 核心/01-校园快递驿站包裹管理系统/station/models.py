import uuid

from django.db import models


class IssueAiTask(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner_id = models.PositiveBigIntegerField(db_index=True)
    observation = models.CharField(max_length=300)
    status = models.CharField(max_length=12, default="queued")
    result = models.JSONField(default=dict)
    error = models.CharField(max_length=48, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at = models.DateTimeField(null=True)
