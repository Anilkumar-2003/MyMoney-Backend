"""Idempotent MongoDB Atlas initialization script for MyMoney.

Usage:
    python database/init_db.py
"""
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(BACKEND_DIR / '.env')

from database.mongodb import (  # noqa: E402
    DatabaseError,
    ensure_collections_and_indexes,
    get_database,
    validate_connection,
)

REQUIRED_COLLECTIONS = ('transactions', 'users', 'app_settings')


def initialize_database() -> dict:
    """Validate MongoDB connection, create missing collections, and ensure indexes."""
    ping_info = validate_connection()
    db = get_database()
    result = ensure_collections_and_indexes(db)

    missing = [name for name in REQUIRED_COLLECTIONS if name not in result['collections']]
    if missing:
        raise DatabaseError(f'Missing required collections after initialization: {missing}')

    result['ping_ok'] = ping_info['ok']
    return result


def main() -> int:
    print('Initializing MyMoney MongoDB database...')
    try:
        status = initialize_database()
    except DatabaseError as exc:
        print(f'[ERROR] Database initialization failed: {exc}', file=sys.stderr)
        print(
            'Verify MONGODB_URI, MONGODB_DATABASE, Atlas database user permissions, '
            'and IP Access List in MongoDB Atlas.',
            file=sys.stderr,
        )
        return 1

    print(f"[OK] Connected to database: {status['database']}")
    if status['created_collections']:
        print(f"[OK] Created collections: {', '.join(status['created_collections'])}")
    else:
        print('[OK] All required collections already exist.')
    print(f"[OK] Verified collections: {', '.join(status['collections'])}")
    print(f"[OK] Verified indexes: {', '.join(status['indexes'])}")
    print('Database initialization complete (no existing data was modified).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
