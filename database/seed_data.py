"""Optional sample transaction seeder for MyMoney.

Never creates a default PIN or production user automatically.
Requires an explicit --confirm flag and an existing user in the users collection.

Usage:
    python database/seed_data.py --username admin --confirm
"""
import argparse
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from bson.decimal128 import Decimal128
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(BACKEND_DIR / '.env')

from database.mongodb import DatabaseError, get_database, validate_connection  # noqa: E402


SAMPLE_TRANSACTIONS = [
    {
        'amount': Decimal128(Decimal('30000.00')),
        'type': 'CREDIT',
        'category': 'Salary',
        'description': 'Monthly Salary',
        'date': datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc),
    },
    {
        'amount': Decimal128(Decimal('500.00')),
        'type': 'DEBIT',
        'category': 'Food',
        'description': 'Lunch',
        'date': datetime(2026, 12, 2, 0, 0, 0, tzinfo=timezone.utc),
    },
    {
        'amount': Decimal128(Decimal('1000.00')),
        'type': 'DEBIT',
        'category': 'Fuel',
        'description': 'Petrol',
        'date': datetime(2026, 12, 2, 0, 0, 0, tzinfo=timezone.utc),
    },
]


def seed_sample_transactions(username: str) -> int:
    """Insert sample transactions for an existing user."""
    validate_connection()
    db = get_database()
    user = db['users'].find_one({'username': username, 'is_active': True})
    if not user:
        raise ValueError(
            f"User '{username}' not found in MongoDB 'users' collection. "
            "Run 'python manage.py create_admin_pin' first."
        )

    now = datetime.now(timezone.utc)
    docs = [
        {
            **item,
            'user_id': user['_id'],
            'created_at': now,
            'updated_at': now,
        }
        for item in SAMPLE_TRANSACTIONS
    ]
    result = db['transactions'].insert_many(docs)
    return len(result.inserted_ids)


def main() -> int:
    parser = argparse.ArgumentParser(description='Seed optional sample transactions into MyMoney.')
    parser.add_argument('--username', default='admin', help='Existing username in MongoDB users collection')
    parser.add_argument(
        '--confirm',
        action='store_true',
        help='Required confirmation flag to insert sample records.',
    )
    args = parser.parse_args()

    if not args.confirm:
        print('Aborted: pass --confirm to explicitly insert sample transactions.')
        return 1

    try:
        count = seed_sample_transactions(args.username)
    except (DatabaseError, ValueError) as exc:
        print(f'[ERROR] {exc}', file=sys.stderr)
        return 1

    print(f"[OK] Inserted {count} sample transactions for user '{args.username}'.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
