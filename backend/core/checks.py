"""System checks for the core app (`manage.py check --deploy`)."""

from django.conf import settings
from django.core.checks import Tags, Warning, register

from core.fields import encryption_enabled


@register(Tags.security, deploy=True)
def dsn_encryption_key_is_set(app_configs, **kwargs):
    if settings.DEBUG or encryption_enabled():
        return []
    return [
        Warning(
            "DSN_ENCRYPTION_KEY is not set: saved database connection strings, "
            "which contain passwords, are stored as plain text.",
            hint=(
                "Create a key with `python manage.py encrypt_dsns --generate-key`, set it as "
                "DSN_ENCRYPTION_KEY, then run `python manage.py encrypt_dsns`."
            ),
            id="core.W001",
        )
    ]
