import os
import unittest
from bson.decimal128 import Decimal128
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.services import create_or_update_admin_pin
from database.init_db import initialize_database
from database.mongodb import reset_client, set_client_override
from database.test_helpers import InMemoryMongoClient


class TransactionAndDashboardTests(TestCase):
    def setUp(self):
        self.mongo = InMemoryMongoClient()
        set_client_override(self.mongo, db_name='MYMONEY_TEST')
        initialize_database()
        create_or_update_admin_pin('1234', username='admin')
        self.client = APIClient()
        self.client.post('/api/auth/login/', {'pin': '1234'}, format='json')

    def tearDown(self):
        reset_client()

    def test_unauthorized_access_is_rejected(self):
        anon = APIClient()
        self.assertEqual(anon.get('/api/dashboard/').status_code, 401)
        self.assertEqual(anon.get('/api/transactions/').status_code, 401)
        self.assertEqual(
            anon.post('/api/transactions/', {}, format='json').status_code,
            401,
        )

    def test_add_edit_delete_and_dashboard_calculations(self):
        # Create CREDIT transaction
        res1 = self.client.post(
            '/api/transactions/',
            {
                'amount': 30000,
                'type': 'CREDIT',
                'category': 'Salary',
                'description': 'Monthly salary',
                'date': '2026-12-01',
            },
            format='json',
        )
        self.assertEqual(res1.status_code, 201)
        salary_id = res1.data['id']

        # Verify Decimal128 storage in MongoDB
        raw_doc = self.mongo['MYMONEY_TEST']['transactions'].find_one({})
        self.assertIsInstance(raw_doc['amount'], Decimal128)

        # Create DEBIT transactions in Dec 2026 and Nov 2026
        res2 = self.client.post(
            '/api/transactions/',
            {
                'amount': 500,
                'type': 'DEBIT',
                'category': 'Food',
                'description': 'Lunch',
                'date': '2026-12-02',
            },
            format='json',
        )
        self.assertEqual(res2.status_code, 201)
        food_id = res2.data['id']

        res3 = self.client.post(
            '/api/transactions/',
            {
                'amount': 1000,
                'type': 'DEBIT',
                'category': 'Fuel',
                'description': 'Petrol',
                'date': '2026-11-15',
            },
            format='json',
        )
        self.assertEqual(res3.status_code, 201)

        # Dashboard summary for Dec 2026
        dash = self.client.get('/api/dashboard/?month=12&year=2026')
        self.assertEqual(dash.status_code, 200)
        self.assertEqual(dash.data['total_credit'], 30000.0)
        self.assertEqual(dash.data['total_debit'], 1500.0)
        self.assertEqual(dash.data['total_balance'], 28500.0)
        self.assertEqual(dash.data['monthly_expense'], 500.0)

        # Edit Food transaction
        upd = self.client.put(
            f'/api/transactions/{food_id}/',
            {
                'amount': 750,
                'type': 'DEBIT',
                'category': 'Food',
                'description': 'Dinner',
                'date': '2026-12-02',
            },
            format='json',
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.data['amount'], 750.0)

        # Verify updated dashboard balance
        dash2 = self.client.get('/api/dashboard/?month=12&year=2026')
        self.assertEqual(dash2.data['total_balance'], 28250.0)
        self.assertEqual(dash2.data['monthly_expense'], 750.0)

        # Date & Month filtering
        by_date = self.client.get('/api/transactions/by-date/?date=2026-12-02')
        self.assertEqual(by_date.status_code, 200)
        self.assertEqual(len(by_date.data['items']), 1)

        by_month = self.client.get('/api/transactions/by-month/?month=12&year=2026')
        self.assertEqual(by_month.status_code, 200)
        self.assertEqual(len(by_month.data['items']), 2)

        by_type = self.client.get('/api/transactions/by-type/?type=CREDIT')
        self.assertEqual(by_type.status_code, 200)
        self.assertEqual(len(by_type.data['items']), 1)

        by_cat = self.client.get('/api/transactions/by-category/?category=Fuel')
        self.assertEqual(by_cat.status_code, 200)
        self.assertEqual(len(by_cat.data['items']), 1)

        monthly_sum = self.client.get('/api/transactions/monthly-summary/?year=2026')
        self.assertEqual(monthly_sum.status_code, 200)
        dec_row = next(r for r in monthly_sum.data['months'] if r['month'] == 12)
        self.assertEqual(dec_row['total_debit'], 750.0)

        # Delete transaction
        del_res = self.client.delete(f'/api/transactions/{salary_id}/')
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(self.client.get(f'/api/transactions/{salary_id}/').status_code, 404)

    def test_invalid_object_id_and_invalid_transaction_rejected(self):
        self.assertEqual(self.client.get('/api/transactions/not-an-objectid/').status_code, 400)
        self.assertEqual(
            self.client.post(
                '/api/transactions/',
                {'amount': 0, 'type': 'DEBIT', 'category': 'Food', 'date': '2026-12-02'},
                format='json',
            ).status_code,
            400,
        )

    def test_health_endpoint_is_public(self):
        anon = APIClient()
        res = anon.get('/api/health/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data, {'status': 'ok', 'service': 'MyMoney API'})


@unittest.skipUnless(
    os.environ.get('RUN_MONGODB_INTEGRATION') == '1' and os.environ.get('TEST_MONGODB_URI'),
    'Live MongoDB Atlas integration test requires RUN_MONGODB_INTEGRATION=1 and TEST_MONGODB_URI',
)
class LiveAtlasIntegrationTests(TestCase):
    """Non-destructive integration test targeting an isolated test database only."""

    def test_atlas_ping_and_init(self):
        from pymongo import MongoClient
        from database.mongodb import validate_connection

        client = MongoClient(os.environ['TEST_MONGODB_URI'], serverSelectionTimeoutMS=5000)
        set_client_override(client, db_name=os.environ.get('TEST_MONGODB_DATABASE', 'MYMONEY_INTEGRATION_TEST'))
        try:
            ping = validate_connection()
            self.assertTrue(ping['ok'])
            status = initialize_database()
            self.assertIn('transactions', status['collections'])
        finally:
            reset_client()
