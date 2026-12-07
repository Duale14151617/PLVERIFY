from django.conf import settings
from django.db import models
from documents.models import Document


class AuditLog(models.Model):
    """Who did what, and when. Append-only: never edited from the portal."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=30)  # created, edited, approved, revoked, downloaded, deleted
    document = models.ForeignKey(Document, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit")
    detail = models.CharField(max_length=300, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at"]
