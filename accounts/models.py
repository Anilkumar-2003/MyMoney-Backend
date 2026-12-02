from django.db import models


class LoginAttempt(models.Model):
    """Internal SQLite model solely for failed PIN attempt rate limiting and lockout."""

    identifier = models.CharField(max_length=128, unique=True)
    failed_attempts = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'accounts'

    def __str__(self) -> str:
        return f'{self.identifier} ({self.failed_attempts})'
