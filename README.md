# MyMoney Backend (Django REST Framework + MongoDB Atlas)

## Overview

The MyMoney backend exposes a secure session-authenticated REST API built with **Django**, **Django REST Framework**, and **PyMongo**.

- All financial transactions (`transactions`), users (`users`), and application preferences (`app_settings`) are stored in **MongoDB Atlas** (`MYMONEY` database).
- Django's default SQLite database (`db.sqlite3`) is used exclusively for internal server-side session storage and failed-login rate limiting.
- Financial amounts use BSON `Decimal128` and document IDs use BSON `ObjectId`.

See [database/database_structure.md](./database/database_structure.md) (and [database_structure.md](./database_structure.md)) for the full MongoDB schema, BSON types, indexes, and sample queries.

## Local Setup (Windows)

```bash
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` with your MongoDB Atlas connection string (`MONGODB_URI`), `MONGODB_DATABASE=MYMONEY`, and `DJANGO_SECRET_KEY`.

```bash
# 1. Create internal Django SQLite tables for sessions & lockout tracking
python manage.py migrate

# 2. Validate MongoDB Atlas connection, create collections, and create indexes
python database/init_db.py

# 3. Securely set the administrator 4-6 digit PIN in MongoDB
python manage.py create_admin_pin

# 4. (Optional) Seed sample transactions for testing
python database/seed_data.py --username admin --confirm

# 5. Start development server
python manage.py runserver
```

## Running Tests

Unit tests use an isolated in-memory MongoDB double (`database/test_helpers.py`) and never touch your live Atlas cluster:

```bash
python manage.py test
```

To run the non-destructive live integration test against a separate test database:

```bash
set RUN_MONGODB_INTEGRATION=1
set TEST_MONGODB_URI=mongodb+srv://...
set TEST_MONGODB_DATABASE=MYMONEY_INTEGRATION_TEST
python manage.py test transactions.tests.LiveAtlasIntegrationTests
```
