from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import math
from typing import Optional
from zoneinfo import ZoneInfo

from bson import ObjectId
from bson.decimal128 import Decimal128
from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from accounts.services import ensure_default_app_settings
from database.mongodb import DatabaseOperationError, get_collection

TRANSACTION_TYPES = ('CREDIT', 'DEBIT')
TRANSACTION_CATEGORIES = (
    'Food',
    'Fuel',
    'Shopping',
    'Salary',
    'Bills',
    'Investment',
    'Entertainment',
    'Others',
)
DEFAULT_TIMEZONE = ZoneInfo('Asia/Kolkata')


class TransactionServiceError(Exception):
    """Base error for transaction operations."""


class InvalidObjectIdError(TransactionServiceError):
    """Raised when an ID is not a valid MongoDB ObjectId."""


class ValidationServiceError(TransactionServiceError):
    """Raised when query or payload parameters fail validation."""


class TransactionNotFoundError(TransactionServiceError):
    """Raised when a transaction is missing or does not belong to the user."""


def parse_object_id(value: str, label: str = 'ID') -> ObjectId:
    if not isinstance(value, str) or not ObjectId.is_valid(value):
        raise InvalidObjectIdError(f'Invalid {label} format.')
    return ObjectId(value)


def to_decimal128(amount) -> Decimal128:
    try:
        dec = Decimal(str(amount)).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationServiceError('Amount must be a valid number.') from exc
    if dec <= Decimal('0'):
        raise ValidationServiceError('Amount must be greater than zero.')
    return Decimal128(dec)


def decimal_to_float(value) -> float:
    if isinstance(value, Decimal128):
        return float(value.to_decimal().quantize(Decimal('0.01')))
    if isinstance(value, Decimal):
        return float(value.quantize(Decimal('0.01')))
    if value is None:
        return 0.0
    return float(Decimal(str(value)).quantize(Decimal('0.01')))


def parse_iso_date(date_value) -> datetime:
    if isinstance(date_value, datetime):
        d = date_value.date()
    elif isinstance(date_value, date):
        d = date_value
    elif isinstance(date_value, str):
        try:
            d = datetime.strptime(date_value.strip(), '%Y-%m-%d').date()
        except ValueError as exc:
            raise ValidationServiceError('Date must be in YYYY-MM-DD format.') from exc
    else:
        raise ValidationServiceError('Date must be in YYYY-MM-DD format.')

    return datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=timezone.utc)


def month_bounds(month: int, year: int) -> tuple[datetime, datetime]:
    if not (1 <= month <= 12):
        raise ValidationServiceError('Month must be between 1 and 12.')
    if not (1970 <= year <= 2100):
        raise ValidationServiceError('Year must be between 1970 and 2100.')

    start = datetime(year, month, 1, 0, 0, 0, tzinfo=timezone.utc)
    if month == 12:
        end = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    else:
        end = datetime(year, month + 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    return start, end


def current_ist_date() -> date:
    return datetime.now(DEFAULT_TIMEZONE).date()


def serialize_transaction(doc: dict) -> dict:
    tx_date = doc.get('date')
    if isinstance(tx_date, datetime):
        date_str = tx_date.strftime('%Y-%m-%d')
    else:
        date_str = str(tx_date)

    created_at = doc.get('created_at')
    updated_at = doc.get('updated_at')

    return {
        'id': str(doc['_id']),
        'user_id': str(doc['user_id']),
        'amount': decimal_to_float(doc.get('amount')),
        'type': doc.get('type'),
        'category': doc.get('category'),
        'description': doc.get('description') or '',
        'date': date_str,
        'created_at': created_at.isoformat() if isinstance(created_at, datetime) else None,
        'updated_at': updated_at.isoformat() if isinstance(updated_at, datetime) else None,
    }


def create_transaction(user_id: str, data: dict) -> dict:
    user_oid = parse_object_id(user_id, 'user_id')
    tx_type = str(data.get('type', '')).upper()
    if tx_type not in TRANSACTION_TYPES:
        raise ValidationServiceError('Type must be CREDIT or DEBIT.')

    category = data.get('category')
    if category not in TRANSACTION_CATEGORIES:
        raise ValidationServiceError('Invalid transaction category.')

    amount_dec = to_decimal128(data.get('amount'))
    tx_date = parse_iso_date(data.get('date'))
    description = (data.get('description') or '').strip()
    now = datetime.now(timezone.utc)

    doc = {
        'user_id': user_oid,
        'amount': amount_dec,
        'type': tx_type,
        'category': category,
        'description': description,
        'date': tx_date,
        'created_at': now,
        'updated_at': now,
    }

    try:
        res = get_collection('transactions').insert_one(doc)
        doc['_id'] = res.inserted_id
    except PyMongoError as exc:
        raise DatabaseOperationError('Failed to save transaction to MongoDB.') from exc

    return serialize_transaction(doc)


def get_transaction_by_id(user_id: str, tx_id: str) -> dict:
    user_oid = parse_object_id(user_id, 'user_id')
    tx_oid = parse_object_id(tx_id, 'transaction id')

    try:
        doc = get_collection('transactions').find_one({'_id': tx_oid, 'user_id': user_oid})
    except PyMongoError as exc:
        raise DatabaseOperationError('Failed to fetch transaction from MongoDB.') from exc

    if not doc:
        raise TransactionNotFoundError('Transaction not found.')
    return serialize_transaction(doc)


def update_transaction(user_id: str, tx_id: str, data: dict) -> dict:
    user_oid = parse_object_id(user_id, 'user_id')
    tx_oid = parse_object_id(tx_id, 'transaction id')

    tx_type = str(data.get('type', '')).upper()
    if tx_type not in TRANSACTION_TYPES:
        raise ValidationServiceError('Type must be CREDIT or DEBIT.')

    category = data.get('category')
    if category not in TRANSACTION_CATEGORIES:
        raise ValidationServiceError('Invalid transaction category.')

    amount_dec = to_decimal128(data.get('amount'))
    tx_date = parse_iso_date(data.get('date'))
    description = (data.get('description') or '').strip()
    now = datetime.now(timezone.utc)

    try:
        col = get_collection('transactions')
        result = col.update_one(
            {'_id': tx_oid, 'user_id': user_oid},
            {
                '$set': {
                    'amount': amount_dec,
                    'type': tx_type,
                    'category': category,
                    'description': description,
                    'date': tx_date,
                    'updated_at': now,
                }
            },
        )
        if result.matched_count == 0:
            raise TransactionNotFoundError('Transaction not found.')
        updated = col.find_one({'_id': tx_oid, 'user_id': user_oid})
    except TransactionNotFoundError:
        raise
    except PyMongoError as exc:
        raise DatabaseOperationError('Failed to update transaction in MongoDB.') from exc

    return serialize_transaction(updated)


def delete_transaction(user_id: str, tx_id: str) -> None:
    user_oid = parse_object_id(user_id, 'user_id')
    tx_oid = parse_object_id(tx_id, 'transaction id')

    try:
        result = get_collection('transactions').delete_one({'_id': tx_oid, 'user_id': user_oid})
    except PyMongoError as exc:
        raise DatabaseOperationError('Failed to delete transaction from MongoDB.') from exc

    if result.deleted_count == 0:
        raise TransactionNotFoundError('Transaction not found.')


def list_transactions(
    user_id: str,
    page: int = 1,
    limit: int = 10,
    tx_type: Optional[str] = None,
    category: Optional[str] = None,
    date_str: Optional[str] = None,
    month: Optional[int] = None,
    year: Optional[int] = None,
) -> dict:
    user_oid = parse_object_id(user_id, 'user_id')
    if page < 1:
        raise ValidationServiceError('Page must be at least 1.')
    if limit < 1 or limit > 100:
        raise ValidationServiceError('Limit must be between 1 and 100.')

    query: dict = {'user_id': user_oid}

    if tx_type:
        upper_type = tx_type.strip().upper()
        if upper_type not in TRANSACTION_TYPES:
            raise ValidationServiceError('Type must be CREDIT or DEBIT.')
        query['type'] = upper_type

    if category:
        clean_cat = category.strip()
        if clean_cat not in TRANSACTION_CATEGORIES:
            raise ValidationServiceError('Invalid category filter.')
        query['category'] = clean_cat

    if date_str:
        day_start = parse_iso_date(date_str)
        day_end = datetime(
            day_start.year,
            day_start.month,
            day_start.day,
            23,
            59,
            59,
            999999,
            tzinfo=timezone.utc,
        )
        query['date'] = {'$gte': day_start, '$lte': day_end}
    elif month is not None or year is not None:
        today = current_ist_date()
        target_month = month if month is not None else today.month
        target_year = year if year is not None else today.year
        start, end = month_bounds(target_month, target_year)
        query['date'] = {'$gte': start, '$lt': end}

    try:
        col = get_collection('transactions')
        total = col.count_documents(query)
        skip = (page - 1) * limit
        cursor = (
            col.find(query)
            .sort([('date', DESCENDING), ('created_at', DESCENDING), ('_id', DESCENDING)])
            .skip(skip)
            .limit(limit)
        )
        items = [serialize_transaction(doc) for doc in cursor]
    except PyMongoError as exc:
        raise DatabaseOperationError('Failed to fetch transactions from MongoDB.') from exc

    total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1
    return {
        'items': items,
        'total': total,
        'page': page,
        'limit': limit,
        'total_pages': total_pages,
    }


def get_app_settings(user_id: str) -> dict:
    user_oid = parse_object_id(user_id, 'user_id')
    try:
        doc = ensure_default_app_settings(user_oid)
    except PyMongoError as exc:
        raise DatabaseOperationError('Failed to fetch settings from MongoDB.') from exc

    return {
        'id': str(doc['_id']),
        'user_id': str(doc['user_id']),
        'currency': doc.get('currency', 'INR'),
        'reminders_enabled': bool(doc.get('reminders_enabled', True)),
        'reminder_start': doc.get('reminder_start', '06:00'),
        'reminder_end': doc.get('reminder_end', '22:00'),
    }


def update_app_settings(user_id: str, data: dict) -> dict:
    user_oid = parse_object_id(user_id, 'user_id')
    try:
        ensure_default_app_settings(user_oid)
        now = datetime.now(timezone.utc)
        update_fields = {'updated_at': now}
        for field in ('currency', 'reminders_enabled', 'reminder_start', 'reminder_end'):
            if field in data:
                update_fields[field] = data[field]

        col = get_collection('app_settings')
        col.update_one({'user_id': user_oid}, {'$set': update_fields})
        doc = col.find_one({'user_id': user_oid})
    except PyMongoError as exc:
        raise DatabaseOperationError('Failed to update settings in MongoDB.') from exc

    return {
        'id': str(doc['_id']),
        'user_id': str(doc['user_id']),
        'currency': doc.get('currency', 'INR'),
        'reminders_enabled': bool(doc.get('reminders_enabled', True)),
        'reminder_start': doc.get('reminder_start', '06:00'),
        'reminder_end': doc.get('reminder_end', '22:00'),
    }
