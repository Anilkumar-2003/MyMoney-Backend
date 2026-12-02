from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.services import create_or_update_admin_pin
from database.init_db import initialize_database
from database.mongodb import reset_client, set_client_override, validate_connection
from database.test_helpers import InMemoryMongoClient


@override_settings(PIN_MAX_FAILED_ATTEMPTS=3, PIN_LOCKOUT_SECONDS=60)
class PinAuthenticationTests(TestCase):
    def setUp(self):
        self.mongo = InMemoryMongoClient()
        set_client_override(self.mongo, db_name='MYMONEY_TEST')
        initialize_database()
        create_or_update_admin_pin('1234', username='admin')
        self.client = APIClient()

    def tearDown(self):
        reset_client()

    def test_mongodb_connection_and_initialization(self):
        ping = validate_connection()
        self.assertTrue(ping['ok'])
        db = self.mongo['MYMONEY_TEST']
        self.assertEqual(
            sorted(db.list_collection_names()),
            ['app_settings', 'transactions', 'users'],
        )
        self.assertIn('idx_users_username_unique', db['users']._indexes)
        self.assertIn('idx_app_settings_user_unique', db['app_settings']._indexes)

    def test_login_with_correct_pin_and_session_validation(self):
        res = self.client.post('/api/auth/login/', {'pin': '1234'}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['success'])
        self.assertTrue(res.data['authenticated'])

        me_res = self.client.get('/api/auth/me/')
        self.assertEqual(me_res.status_code, 200)
        self.assertTrue(me_res.data['authenticated'])

    def test_login_with_incorrect_pin_and_rate_limit_lockout(self):
        res1 = self.client.post('/api/auth/login/', {'pin': '9999'}, format='json')
        self.assertEqual(res1.status_code, 401)
        self.assertFalse(res1.data['success'])

        res2 = self.client.post('/api/auth/login/', {'pin': '8888'}, format='json')
        self.assertEqual(res2.status_code, 401)

        # Third failed attempt triggers temporary lockout (PIN_MAX_FAILED_ATTEMPTS=3)
        res3 = self.client.post('/api/auth/login/', {'pin': '7777'}, format='json')
        self.assertEqual(res3.status_code, 429)

        # Even valid PIN is blocked while locked out
        res4 = self.client.post('/api/auth/login/', {'pin': '1234'}, format='json')
        self.assertEqual(res4.status_code, 429)

    def test_logout_invalidates_session(self):
        self.client.post('/api/auth/login/', {'pin': '1234'}, format='json')
        logout_res = self.client.post('/api/auth/logout/')
        self.assertEqual(logout_res.status_code, 200)

        me_res = self.client.get('/api/auth/me/')
        self.assertFalse(me_res.data['authenticated'])

        protected = self.client.get('/api/dashboard/')
        self.assertEqual(protected.status_code, 401)

    def test_change_pin_updates_hash_and_invalidates_sessions(self):
        self.client.post('/api/auth/login/', {'pin': '1234'}, format='json')
        change_res = self.client.post(
            '/api/auth/change-pin/',
            {'current_pin': '1234', 'new_pin': '5678'},
            format='json',
        )
        self.assertEqual(change_res.status_code, 200)
        self.assertTrue(change_res.data['success'])

        # Session must be invalidated
        self.assertEqual(self.client.get('/api/dashboard/').status_code, 401)

        # Old PIN fails, new PIN succeeds
        self.assertEqual(
            self.client.post('/api/auth/login/', {'pin': '1234'}, format='json').status_code,
            401,
        )
        self.assertEqual(
            self.client.post('/api/auth/login/', {'pin': '5678'}, format='json').status_code,
            200,
        )
