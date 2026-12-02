import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from bson import ObjectId
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.sessions.models import Session
from django.utils import timezone as dj_timezone
from pymongo.errors import PyMongoError

from accounts.models import LoginAttempt
from database.mongodb import (
    DatabaseOperationError,
    DatabaseTimeoutError,
    get_collection,
)

PIN_PATTERN = re.compile(r'^\d{4,6}$')


class AuthServiceError(Exception):
    """Base authentication service exception."""


class InvalidPinFormatError(AuthServiceError):
    """Raised when PIN does not match 4-6 numeric digits."""


class InvalidPinError(AuthServiceError):
    """Raised when the provided PIN is incorrect."""


class PinNotConfiguredError(AuthServiceError):
    """Raised when no administrator PIN exists in MongoDB."""


class RateLimitExceededError(AuthServiceError):
    """Raised when too many failed PIN attempts trigger a temporary lockout."""

    def __init__(self, message: str, retry_after: int):
        super().__init__(message)
        self.retry_after = retry_after


def validate_pin_format(pin: str) -> str:
    if not isinstance(pin, str) or not PIN_PATTERN.match(pin.strip()):
        raise InvalidPinFormatError('PIN must be 4 to 6 numeric digits.')
    return pin.strip()


def get_client_ip(request) -> str:
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', 'unknown') or 'unknown'


def _attempt_key(username: str, client_ip: str) -> str:
    return f'{username}:{client_ip}'[:128]


def _check_lockout(key: str) -> Optional[LoginAttempt]:
    attempt, _ = LoginAttempt.objects.get_or_create(identifier=key)
    now = dj_timezone.now()
    if attempt.locked_until and attempt.locked_until > now:
        retry_after = max(1, int((attempt.locked_until - now).total_seconds()))
        raise RateLimitExceededError(
            f'Too many failed PIN attempts. Try again in {retry_after} seconds.',
            retry_after=retry_after,
        )
    if attempt.locked_until and attempt.locked_until <= now:
        attempt.failed_attempts = 0
        attempt.locked_until = None
        attempt.save(update_fields=['failed_attempts', 'locked_until', 'updated_at'])
    return attempt


def _record_failed_attempt(attempt: LoginAttempt) -> None:
    max_attempts = getattr(settings, 'PIN_MAX_FAILED_ATTEMPTS', 5)
    lockout_seconds = getattr(settings, 'PIN_LOCKOUT_SECONDS', 300)
    attempt.failed_attempts += 1
    if attempt.failed_attempts >= max_attempts:
        attempt.locked_until = dj_timezone.now() + timedelta(seconds=lockout_seconds)
    attempt.save(update_fields=['failed_attempts', 'locked_until', 'updated_at'])


def _reset_attempts(attempt: LoginAttempt) -> None:
    if attempt.failed_attempts or attempt.locked_until:
        attempt.failed_attempts = 0
        attempt.locked_until = None
        attempt.save(update_fields=['failed_attempts', 'locked_until', 'updated_at'])


def get_user_by_username(username: str = 'admin') -> Optional[dict]:
    try:
        return get_collection('users').find_one({'username': username, 'is_active': True})
    except PyMongoError as exc:
        raise DatabaseOperationError('Unable to query user record from MongoDB.') from exc


def get_user_by_id(user_id: str) -> Optional[dict]:
    if not ObjectId.is_valid(user_id):
        return None
    try:
        return get_collection('users').find_one({'_id': ObjectId(user_id), 'is_active': True})
    except PyMongoError as exc:
        raise DatabaseOperationError('Unable to query user record from MongoDB.') from exc


def ensure_default_app_settings(user_id: ObjectId) -> dict:
    settings_col = get_collection('app_settings')
    existing = settings_col.find_one({'user_id': user_id})
    if existing:
        return existing

    now = datetime.now(timezone.utc)
    doc = {
        'user_id': user_id,
        'currency': 'INR',
        'reminders_enabled': True,
        'reminder_start': '06:00',
        'reminder_end': '22:00',
        'created_at': now,
        'updated_at': now,
    }
    res = settings_col.insert_one(doc)
    doc['_id'] = res.inserted_id
    return doc


def create_or_update_admin_pin(pin: str, username: str = 'admin') -> dict:
    """Create or update the administrator user's salted PIN hash in MongoDB."""
    clean_pin = validate_pin_format(pin)
    pin_hash = make_password(clean_pin)
    now = datetime.now(timezone.utc)
    users_col = get_collection('users')

    existing = users_col.find_one({'username': username})
    if existing:
        users_col.update_one(
            {'_id': existing['_id']},
            {'$set': {'pin_hash': pin_hash, 'is_active': True, 'updated_at': now}},
        )
        user_doc = users_col.find_one({'_id': existing['_id']})
    else:
        doc = {
            'username': username,
            'pin_hash': pin_hash,
            'is_active': True,
            'created_at': now,
            'updated_at': now,
        }
        result = users_col.insert_one(doc)
        doc['_id'] = result.inserted_id
        user_doc = doc

    ensure_default_app_settings(user_doc['_id'])
    return user_doc


def verify_pin_login(pin: str, client_ip: str, username: str = 'admin') -> dict:
    """Verify the submitted PIN against MongoDB with rate limiting."""
    key = _attempt_key(username, client_ip)
    attempt = _check_lockout(key)

    try:
        clean_pin = validate_pin_format(pin)
    except InvalidPinFormatError:
        _record_failed_attempt(attempt)
        if attempt.locked_until:
            lockout_seconds = getattr(settings, 'PIN_LOCKOUT_SECONDS', 300)
            raise RateLimitExceededError(
                f'Too many failed PIN attempts. Locked for {lockout_seconds} seconds.',
                retry_after=lockout_seconds,
            )
        raise InvalidPinError('Invalid PIN.')

    user = get_user_by_username(username)
    if not user or not user.get('pin_hash'):
        raise PinNotConfiguredError(
            'Administrator PIN is not configured. Run python manage.py create_admin_pin.'
        )

    if not check_password(clean_pin, user['pin_hash']):
        _record_failed_attempt(attempt)
        if attempt.locked_until:
            lockout_seconds = getattr(settings, 'PIN_LOCKOUT_SECONDS', 300)
            raise RateLimitExceededError(
                f'Too many failed PIN attempts. Locked for {lockout_seconds} seconds.',
                retry_after=lockout_seconds,
            )
        raise InvalidPinError('Incorrect PIN. Please try again.')

    _reset_attempts(attempt)
    ensure_default_app_settings(user['_id'])
    return user


def change_user_pin(user_id: str, current_pin: str, new_pin: str) -> None:
    """Verify current PIN, update salted PIN hash in MongoDB, and invalidate sessions."""
    clean_current = validate_pin_format(current_pin)
    clean_new = validate_pin_format(new_pin)

    user = get_user_by_id(user_id)
    if not user:
        raise PinNotConfiguredError('User account not found.')

    if not check_password(clean_current, user.get('pin_hash', '')):
        raise InvalidPinError('Current PIN is incorrect.')

    if clean_current == clean_new:
        raise InvalidPinFormatError('New PIN must be different from the current PIN.')

    now = datetime.now(timezone.utc)
    new_hash = make_password(clean_new)
    try:
        get_collection('users').update_one(
            {'_id': user['_id']},
            {'$set': {'pin_hash': new_hash, 'updated_at': now}},
        )
    except PyMongoError as exc:
        raise DatabaseOperationError('Failed to update PIN in MongoDB.') from exc

    # Invalidate all existing sessions after PIN change
    Session.objects.all().delete()
