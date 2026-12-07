import hashlib

from django.conf import settings
from django.db import models
from ministries.models import Ministry


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


class ApiKey(models.Model):
    """One key per integration. Only the SHA-256 of the key is stored."""
    ministry = models.ForeignKey(Ministry, on_delete=models.CASCADE, related_name="api_keys")
    name = models.CharField(max_length=100, help_text="Which system uses this key, e.g. 'Land registry server'")
    prefix = models.CharField(max_length=12, editable=False)
    key_hash = models.CharField(max_length=64, unique=True, editable=False)
    service_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, editable=False,
                                     on_delete=models.PROTECT, related_name="+")
    auto_approve = models.BooleanField(
        default=False, help_text="Documents issued by this key become VALID immediately, "
                                 "skipping the second-person approval. Only for trusted systems.")
    can_revoke = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True, editable=False)

    def __str__(self):
        return f"{self.name} ({self.ministry.name}) {self.prefix}..."
