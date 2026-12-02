import logging
import os
import sys

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class AccountsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'

    def ready(self):
        # Validate MongoDB Atlas connection when serving web traffic (skip CLI maintenance/tests)
        if os.environ.get('SKIP_MONGODB_STARTUP_CHECK', '').lower() in ('1', 'true', 'yes'):
            return
        if len(sys.argv) > 1 and sys.argv[1] in ('makemigrations', 'migrate', 'collectstatic', 'test', 'check'):
            return
        from database.mongodb import DatabaseError, validate_connection

        try:
            validate_connection()
        except DatabaseError as exc:
            logger.warning('MongoDB startup validation warning: %s', exc)
