import os
import threading
from typing import Optional

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import (
    ConfigurationError,
    ConnectionFailure,
    OperationFailure,
    PyMongoError,
    ServerSelectionTimeoutError,
)


class DatabaseError(Exception):
    """Base exception for MongoDB layer failures."""


class DatabaseConfigError(DatabaseError):
    """Raised when MongoDB configuration is missing or invalid."""


class DatabaseConnectionError(DatabaseError):
    """Raised when MongoDB Atlas cannot be reached or authenticated."""


class DatabaseTimeoutError(DatabaseError):
    """Raised when a MongoDB operation exceeds the configured timeout."""


class DatabaseOperationError(DatabaseError):
    """Raised on unexpected MongoDB command or write errors."""


_client_lock = threading.Lock()
_mongo_client: Optional[MongoClient] = None
_override_db_name: Optional[str] = None


def _get_setting(name: str, default=None):
    try:
        from django.conf import settings

        if settings.configured and hasattr(settings, name):
            val = getattr(settings, name)
            if val not in (None, ''):
                return val
    except Exception:
        pass
    val = os.environ.get(name)
    return val if val not in (None, '') else default


def get_database_name() -> str:
    if _override_db_name:
        return _override_db_name
    return str(_get_setting('MONGODB_DATABASE', 'MYMONEY')).strip() or 'MYMONEY'


def get_mongo_client() -> MongoClient:
    """Return a shared, pooled MongoClient instance."""
    global _mongo_client
    if _mongo_client is not None:
        return _mongo_client

    with _client_lock:
        if _mongo_client is not None:
            return _mongo_client

        uri = str(_get_setting('MONGODB_URI', '')).strip()
        if not uri:
            raise DatabaseConfigError(
                'MONGODB_URI is not configured. Set MONGODB_URI in backend/.env.'
            )

        connect_timeout = int(_get_setting('MONGODB_CONNECT_TIMEOUT_MS', 5000))
        server_timeout = int(_get_setting('MONGODB_SERVER_SELECTION_TIMEOUT_MS', 5000))
        socket_timeout = int(_get_setting('MONGODB_SOCKET_TIMEOUT_MS', 10000))
        max_pool = int(_get_setting('MONGODB_MAX_POOL_SIZE', 20))
        min_pool = int(_get_setting('MONGODB_MIN_POOL_SIZE', 1))

        try:
            _mongo_client = MongoClient(
                uri,
                connectTimeoutMS=connect_timeout,
                serverSelectionTimeoutMS=server_timeout,
                socketTimeoutMS=socket_timeout,
                maxPoolSize=max_pool,
                minPoolSize=min_pool,
                retryWrites=True,
                tz_aware=True,
            )
        except ConfigurationError as exc:
            raise DatabaseConfigError(f'Invalid MONGODB_URI configuration: {exc}') from exc
        except PyMongoError as exc:
            raise DatabaseConnectionError('Unable to initialize MongoDB client.') from exc

        return _mongo_client


def set_client_override(client: MongoClient, db_name: Optional[str] = None) -> None:
    """Inject a test/mock MongoClient without mutating global environment secrets."""
    global _mongo_client, _override_db_name
    with _client_lock:
        _mongo_client = client
        _override_db_name = db_name


def reset_client() -> None:
    """Close and clear the cached MongoClient singleton."""
    global _mongo_client, _override_db_name
    with _client_lock:
        if _mongo_client is not None:
            try:
                _mongo_client.close()
            except Exception:
                pass
        _mongo_client = None
        _override_db_name = None


def validate_connection() -> dict:
    """Ping MongoDB to verify connectivity and credentials."""
    client = get_mongo_client()
    try:
        result = client.admin.command('ping')
        return {'ok': bool(result.get('ok', 0)), 'database': get_database_name()}
    except ServerSelectionTimeoutError as exc:
        raise DatabaseTimeoutError('MongoDB connection timed out.') from exc
    except ConnectionFailure as exc:
        raise DatabaseConnectionError('Failed to connect to MongoDB Atlas.') from exc
    except OperationFailure as exc:
        raise DatabaseConnectionError('MongoDB authentication or command failed.') from exc
    except PyMongoError as exc:
        raise DatabaseOperationError('Unexpected MongoDB error during ping.') from exc


def get_database():
    client = get_mongo_client()
    return client[get_database_name()]


def get_collection(name: str):
    return get_database()[name]


COLLECTION_VALIDATORS = {
    'transactions': {
        '$jsonSchema': {
            'bsonType': 'object',
            'required': ['user_id', 'amount', 'type', 'category', 'date', 'created_at', 'updated_at'],
            'properties': {
                'user_id': {'bsonType': 'objectId'},
                'amount': {'bsonType': ['decimal', 'double', 'int', 'long']},
                'type': {'enum': ['CREDIT', 'DEBIT']},
                'category': {
                    'enum': [
                        'Food',
                        'Fuel',
                        'Shopping',
                        'Salary',
                        'Bills',
                        'Investment',
                        'Entertainment',
                        'Others',
                    ]
                },
                'description': {'bsonType': ['string', 'null']},
                'date': {'bsonType': 'date'},
                'created_at': {'bsonType': 'date'},
                'updated_at': {'bsonType': 'date'},
            },
        }
    },
    'users': {
        '$jsonSchema': {
            'bsonType': 'object',
            'required': ['username', 'pin_hash', 'is_active', 'created_at', 'updated_at'],
            'properties': {
                'username': {'bsonType': 'string', 'minLength': 1},
                'pin_hash': {'bsonType': 'string', 'minLength': 1},
                'is_active': {'bsonType': 'bool'},
                'created_at': {'bsonType': 'date'},
                'updated_at': {'bsonType': 'date'},
            },
        }
    },
    'app_settings': {
        '$jsonSchema': {
            'bsonType': 'object',
            'required': ['user_id', 'currency', 'reminders_enabled', 'reminder_start', 'reminder_end', 'created_at', 'updated_at'],
            'properties': {
                'user_id': {'bsonType': 'objectId'},
                'currency': {'bsonType': 'string'},
                'reminders_enabled': {'bsonType': 'bool'},
                'reminder_start': {'bsonType': 'string'},
                'reminder_end': {'bsonType': 'string'},
                'created_at': {'bsonType': 'date'},
                'updated_at': {'bsonType': 'date'},
            },
        }
    },
}


def ensure_collections_and_indexes(db=None) -> dict:
    """Create missing collections and ensure all indexes exist idempotently."""
    target_db = db if db is not None else get_database()
    existing = set(target_db.list_collection_names())
    created_collections = []

    for name in ('transactions', 'users', 'app_settings'):
        if name not in existing:
            validator = COLLECTION_VALIDATORS.get(name)
            try:
                target_db.create_collection(name, validator=validator)
            except OperationFailure:
                # Fallback if validator options are restricted on a constrained environment
                target_db.create_collection(name)
            created_collections.append(name)

    transactions_col = target_db['transactions']
    users_col = target_db['users']
    settings_col = target_db['app_settings']

    indexes_created = []
    indexes_created.append(
        transactions_col.create_index(
            [('user_id', ASCENDING), ('date', DESCENDING)],
            name='idx_transactions_user_date_desc',
        )
    )
    indexes_created.append(
        transactions_col.create_index(
            [('user_id', ASCENDING), ('type', ASCENDING)],
            name='idx_transactions_user_type',
        )
    )
    indexes_created.append(
        transactions_col.create_index(
            [('user_id', ASCENDING), ('category', ASCENDING)],
            name='idx_transactions_user_category',
        )
    )
    indexes_created.append(
        transactions_col.create_index(
            [('user_id', ASCENDING), ('_id', ASCENDING)],
            name='idx_transactions_user_id_objid',
        )
    )
    indexes_created.append(
        users_col.create_index(
            [('username', ASCENDING)],
            unique=True,
            name='idx_users_username_unique',
        )
    )
    indexes_created.append(
        settings_col.create_index(
            [('user_id', ASCENDING)],
            unique=True,
            name='idx_app_settings_user_unique',
        )
    )

    final_collections = sorted(target_db.list_collection_names())
    return {
        'database': target_db.name,
        'created_collections': created_collections,
        'collections': final_collections,
        'indexes': indexes_created,
    }
