import getpass
from django.core.management.base import BaseCommand, CommandError

from accounts.services import InvalidPinFormatError, create_or_update_admin_pin
from database.mongodb import DatabaseError, ensure_collections_and_indexes, validate_connection


class Command(BaseCommand):
    help = 'Securely configure or update the administrator PIN in MongoDB Atlas.'

    def add_arguments(self, parser):
        parser.add_argument('--username', default='admin', help='Username to configure (default: admin)')
        parser.add_argument('--pin', default=None, help='4-6 digit PIN (if omitted, prompts securely)')

    def handle(self, *args, **options):
        username = options['username'].strip() or 'admin'
        pin = options.get('pin')

        if pin is None:
            pin = getpass.getpass('Enter 4-6 digit PIN: ')
            confirm = getpass.getpass('Confirm PIN: ')
            if pin != confirm:
                raise CommandError('PIN entries do not match.')

        try:
            validate_connection()
            ensure_collections_and_indexes()
            user = create_or_update_admin_pin(pin, username=username)
        except InvalidPinFormatError as exc:
            raise CommandError(str(exc)) from exc
        except DatabaseError as exc:
            raise CommandError(f'MongoDB error: {exc}') from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"Administrator PIN securely hashed and saved in MongoDB for user '{user['username']}' (id={user['_id']})."
            )
        )
