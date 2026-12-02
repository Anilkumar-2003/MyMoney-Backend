from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from database.mongodb import DatabaseOperationError, get_collection
from transactions.services.transaction_service import (
    current_ist_date,
    decimal_to_float,
    get_app_settings,
    month_bounds,
    parse_object_id,
    serialize_transaction,
)


def _sum_decimal(value) -> Decimal:
    if value is None:
        return Decimal('0.00')
    return Decimal(str(decimal_to_float(value))).quantize(Decimal('0.01'))


def get_dashboard_summary(
    user_id: str,
    month: Optional[int] = None,
    year: Optional[int] = None,
) -> dict:
    """Compute total balance, credit, debit, and monthly expense via MongoDB aggregation."""
    user_oid = parse_object_id(user_id, 'user_id')
    today = current_ist_date()
    target_month = month if month is not None else today.month
    target_year = year if year is not None else today.year
    month_start, month_end = month_bounds(target_month, target_year)

    col = get_collection('transactions')

    totals_pipeline = [
        {'$match': {'user_id': user_oid}},
        {'$group': {'_id': '$type', 'total': {'$sum': '$amount'}}},
    ]
    monthly_pipeline = [
        {
            '$match': {
                'user_id': user_oid,
                'type': 'DEBIT',
                'date': {'$gte': month_start, '$lt': month_end},
            }
        },
        {'$group': {'_id': None, 'total': {'$sum': '$amount'}}},
    ]

    try:
        totals_rows = list(col.aggregate(totals_pipeline))
        monthly_rows = list(col.aggregate(monthly_pipeline))
    except PyMongoError as exc:
        raise DatabaseOperationError('Failed to calculate dashboard totals from MongoDB.') from exc

    total_credit = Decimal('0.00')
    total_debit = Decimal('0.00')
    for row in totals_rows:
        if row.get('_id') == 'CREDIT':
            total_credit = _sum_decimal(row.get('total'))
        elif row.get('_id') == 'DEBIT':
            total_debit = _sum_decimal(row.get('total'))

    total_balance = (total_credit - total_debit).quantize(Decimal('0.01'))
    monthly_expense = _sum_decimal(monthly_rows[0].get('total')) if monthly_rows else Decimal('0.00')
    app_settings = get_app_settings(user_id)

    return {
        'total_balance': float(total_balance),
        'total_credit': float(total_credit),
        'total_debit': float(total_debit),
        'monthly_expense': float(monthly_expense),
        'currency': app_settings.get('currency', 'INR'),
        'month': target_month,
        'year': target_year,
    }


def get_recent_transactions(user_id: str, limit: int = 5) -> list[dict]:
    user_oid = parse_object_id(user_id, 'user_id')
    safe_limit = max(1, min(limit, 50))
    try:
        cursor = (
            get_collection('transactions')
            .find({'user_id': user_oid})
            .sort([('date', DESCENDING), ('created_at', DESCENDING), ('_id', DESCENDING)])
            .limit(safe_limit)
        )
        return [serialize_transaction(doc) for doc in cursor]
    except PyMongoError as exc:
        raise DatabaseOperationError('Failed to fetch recent transactions from MongoDB.') from exc


def get_monthly_expense_summary(user_id: str, year: Optional[int] = None) -> dict:
    """Return monthly DEBIT totals for all 12 months of the requested year."""
    user_oid = parse_object_id(user_id, 'user_id')
    target_year = year if year is not None else current_ist_date().year
    year_start = datetime(target_year, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    year_end = datetime(target_year + 1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

    pipeline = [
        {
            '$match': {
                'user_id': user_oid,
                'type': 'DEBIT',
                'date': {'$gte': year_start, '$lt': year_end},
            }
        },
        {
            '$group': {
                '_id': {'$month': '$date'},
                'total_debit': {'$sum': '$amount'},
            }
        },
        {'$sort': {'_id': 1}},
    ]

    try:
        rows = list(get_collection('transactions').aggregate(pipeline))
    except PyMongoError as exc:
        raise DatabaseOperationError('Failed to calculate monthly summary from MongoDB.') from exc

    totals_by_month = {row['_id']: float(_sum_decimal(row.get('total_debit'))) for row in rows}
    months = [
        {'month': m, 'total_debit': totals_by_month.get(m, 0.0)}
        for m in range(1, 13)
    ]
    return {'year': target_year, 'months': months}
