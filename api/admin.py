import secrets
import uuid

from django.contrib import admin, messages
from django.contrib.auth import get_user_model

from .models import ApiKey, hash_key


@admin.register(ApiKey)
class ApiKeyAdmin(admin.ModelAdmin):
    list_display = ("name", "ministry", "prefix", "auto_approve", "can_revoke", "is_active", "last_used_at")
    list_filter = ("ministry", "is_active")
    fields = ("ministry", "name", "auto_approve", "can_revoke", "is_active",
              "prefix", "service_user", "created_at", "last_used_at")
    readonly_fields = ("prefix", "service_user", "created_at", "last_used_at")

    def save_model(self, request, obj, form, change):
        if change:
            return super().save_model(request, obj, form, change)
        raw = "pv_" + secrets.token_urlsafe(32)
        obj.key_hash = hash_key(raw)
        obj.prefix = raw[:10]
        user = get_user_model()(username=f"api-{obj.ministry.slug}-{uuid.uuid4().hex[:6]}")
        user.set_unusable_password()
        user.save()
        obj.service_user = user
        super().save_model(request, obj, form, change)
        messages.warning(request, f"API key (copy it now, it is shown only once): {raw}")
