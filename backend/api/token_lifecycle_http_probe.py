"""Owned-only SEC-NEW-4 HTTP acceptance; excluded from ordinary discovery."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import http.client
import json
import os
from pathlib import Path
import secrets
import time
import unittest

from django.urls import include, path


urlpatterns = [path('api/', include('api.urls'))]
CONTEXT = None


class TokenLifecycleHTTPTests(unittest.TestCase):
    def setUp(self):
        if CONTEXT is None:
            self.fail('Run only through backend.settings_token_lifecycle_test')
        from django.contrib.auth.models import User
        from django.db import connections
        from api.models import LoginAdmissionBucket, UserProfile, ROLE_ADMIN, ROLE_SANITATION, ROLE_TOURIST
        from rest_framework.authtoken.models import Token
        connections.close_all()
        LoginAdmissionBucket.objects.all().delete()
        self.prefix = 'token_http_' + secrets.token_hex(5)
        self.password = secrets.token_urlsafe(32)
        self.replacement = secrets.token_urlsafe(32)
        self.user = User.objects.create_user(self.prefix, password=self.password)
        UserProfile.objects.create(user=self.user, role=ROLE_SANITATION)
        self.admin = User.objects.create_user(self.prefix + '_admin', password=self.password)
        UserProfile.objects.create(user=self.admin, role=ROLE_ADMIN)
        self.outsider = User.objects.create_user(self.prefix + '_outsider', password=self.password)
        UserProfile.objects.create(user=self.outsider, role=ROLE_TOURIST)
        self.token = Token.objects.create(user=self.user)
        self.admin_key = Token.objects.create(user=self.admin).key
        self.outsider_key = Token.objects.create(user=self.outsider).key
        self.counter = 0
        self.responses = []
        self.clock_flag = Path(CONTEXT['descriptor']['root']) / 'token-fixed-clock'
        if self.clock_flag.exists():
            self.clock_flag.unlink()

    def tearDown(self):
        if self.clock_flag.exists():
            self.clock_flag.unlink()
        case = {'case': self._testMethodName,
                'statuses': dict(Counter(response['status'] for response in self.responses)),
                'worker_pids': sorted(set(response['worker'] for response in self.responses))}
        CONTEXT['cases'].append(case)
        print(json.dumps(case), flush=True)

    def request(self, path='/api/auth/me/', method='GET', body=None, key=None,
                endpoint=None, headers=None):
        self.counter += 1
        endpoint = endpoint or CONTEXT['endpoints'][self.counter % 2]
        connection = http.client.HTTPConnection('127.0.0.1', endpoint['port'], timeout=20)
        request_headers = {'Content-Type': 'application/json'}
        if key is not None:
            request_headers['Authorization'] = 'Token ' + key
        request_headers.update(headers or {})
        try:
            connection.request(method, path, json.dumps(body) if body is not None else None, request_headers)
            response = connection.getresponse()
            raw = response.read()
            payload = json.loads(raw) if raw else None
            result = {'status': response.status, 'body': payload,
                      'worker': response.getheader('X-Test-Worker-PID')}
            self.responses.append(result)
            return result
        finally:
            connection.close()

    def login(self, password=None, endpoint=None, headers=None):
        return self.request('/api/auth/login/', 'POST',
                            {'username': self.user.username, 'password': password or self.password},
                            endpoint=endpoint, headers=headers)

    def password_change(self, key=None, endpoint=None):
        # Passwords are set through set-password with the actor's own password.
        return self.request(f'/api/sanitation/staff/{self.user.pk}/set-password/', 'POST',
                            {'new_password': self.replacement, 'confirm_password': self.replacement,
                             'current_password': self.password}, key=key or self.admin_key,
                            endpoint=endpoint)

    def expired(self):
        from django.utils import timezone
        from rest_framework.authtoken.models import Token
        Token.objects.filter(pk=self.token.pk).update(created=timezone.now() - timedelta(hours=25))

    def fixed_time(self, instant):
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute('UPDATE token_http_clock SET instant=%s WHERE singleton=true', [instant])
        self.clock_flag.write_text('owned-test-only')

    def await_marker(self, tag, stage):
        marker = Path(CONTEXT['descriptor']['root']) / 'token-audit' / (tag + '-' + stage)
        deadline = time.monotonic() + 8
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(marker.exists(), 'Owned HTTP request did not reach the expected synchronization point')

    def release(self, tag):
        (Path(CONTEXT['descriptor']['root']) / 'token-audit' / (tag + '-release')).write_text('released')

    def test_successful_login_and_authenticated_request(self):
        response = self.login()
        self.assertEqual(response['status'], 200)
        self.assertEqual(self.request(key=response['body']['token'])['status'], 200)

    def test_expired_token_rejected_and_reauthentication_works(self):
        self.expired()
        old = self.token.key
        self.assertEqual(self.request(key=old)['status'], 401)
        response = self.login()
        self.assertEqual(response['status'], 200)
        self.assertTrue(response['body']['token'] != old, 'Expired shared token was reused')
        self.assertEqual(self.request(key=response['body']['token'])['status'], 200)
        self.assertEqual(self.request(key=old)['status'], 401)

    def test_exact_expiry_boundary_and_no_sliding(self):
        from rest_framework.authtoken.models import Token
        created = self.token.created
        self.fixed_time(created + timedelta(hours=24) - timedelta(microseconds=1))
        self.assertEqual(self.request(key=self.token.key)['status'], 200)
        self.assertEqual(self.request(key=self.token.key)['status'], 200)
        self.token.refresh_from_db()
        self.assertEqual(self.token.created, created)
        self.fixed_time(created + timedelta(hours=24))
        self.assertEqual(self.request(key=self.token.key)['status'], 401)
        self.fixed_time(created + timedelta(hours=24, microseconds=1))
        self.assertEqual(self.request(key=self.token.key)['status'], 401)
        self.assertTrue(Token.objects.filter(pk=self.token.pk).exists())

    def test_valid_token_reused_by_login(self):
        created = self.token.created
        response = self.login()
        self.assertEqual(response['status'], 200)
        self.assertTrue(response['body']['token'] == self.token.key, 'Valid token changed')
        self.token.refresh_from_db()
        self.assertEqual(self.token.created, created)

    def test_password_change_revokes_shared_token_across_devices(self):
        for endpoint in CONTEXT['endpoints']:
            self.assertEqual(self.request(key=self.token.key, endpoint=endpoint)['status'], 200)
        self.assertEqual(self.password_change()['status'], 200)
        for endpoint in CONTEXT['endpoints']:
            self.assertEqual(self.request(key=self.token.key, endpoint=endpoint)['status'], 401)
        self.assertEqual(self.login()['status'], 401)
        response = self.login(self.replacement)
        self.assertEqual(response['status'], 200)
        self.assertEqual(self.request(key=response['body']['token'])['status'], 200)

    def test_unauthorized_password_change_does_not_revoke(self):
        from django.contrib.auth.models import User
        before = User.objects.get(pk=self.user.pk).password
        self.assertEqual(self.password_change(key=self.outsider_key)['status'], 403)
        self.assertTrue(User.objects.get(pk=self.user.pk).password == before)
        self.assertEqual(self.request(key=self.token.key)['status'], 200)

    def test_logout_invalidates_both_devices(self):
        self.assertEqual(self.request('/api/auth/logout/', 'POST', key=self.token.key)['status'], 204)
        for endpoint in CONTEXT['endpoints']:
            self.assertEqual(self.request(key=self.token.key, endpoint=endpoint)['status'], 401)

    def test_unrelated_user_save_preserves_valid_token(self):
        self.user.first_name = 'Synthetic'
        self.user.save(update_fields=['first_name'])
        self.assertEqual(self.request(key=self.token.key)['status'], 200)

    def test_concurrent_expired_logins_return_one_valid_shared_token(self):
        from rest_framework.authtoken.models import Token
        self.expired()
        with ThreadPoolExecutor(max_workers=2) as executor:
            calls = [executor.submit(self.login, endpoint=endpoint) for endpoint in CONTEXT['endpoints']]
            results = [call.result(timeout=20) for call in calls]
        self.assertEqual([result['status'] for result in results], [200, 200])
        self.assertTrue(results[0]['body']['token'] == results[1]['body']['token'], 'Concurrent login issued divergent shared tokens')
        self.assertEqual(Token.objects.filter(user=self.user).count(), 1)
        self.assertEqual(self.request(key=results[0]['body']['token'])['status'], 200)

    def test_password_change_after_credential_check_prevents_stale_token_issue(self):
        from rest_framework.authtoken.models import Token
        tag = secrets.token_hex(16)
        with ThreadPoolExecutor(max_workers=1) as executor:
            call = executor.submit(self.login, endpoint=CONTEXT['endpoints'][0],
                headers={'X-Test-ID': tag, 'X-Test-Token-Hold': 'credential-checked'})
            try:
                self.await_marker(tag, 'credential-checked')
                self.assertEqual(self.password_change(endpoint=CONTEXT['endpoints'][1])['status'], 200)
            finally:
                self.release(tag)
            result = call.result(timeout=20)
        self.assertEqual(result['status'], 401)
        self.assertFalse(Token.objects.filter(user=self.user).exists())
        self.assertEqual(self.request(key=self.token.key)['status'], 401)

    def test_login_then_password_change_serializes_on_user_row(self):
        from django.db import connection
        tag = secrets.token_hex(16)
        with ThreadPoolExecutor(max_workers=2) as executor:
            login = executor.submit(self.login, endpoint=CONTEXT['endpoints'][0],
                headers={'X-Test-ID': tag, 'X-Test-Token-Hold': 'token-issued'})
            try:
                self.await_marker(tag, 'token-issued')
                changed = executor.submit(self.password_change, endpoint=CONTEXT['endpoints'][1])
                observed = False
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT COUNT(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() AND wait_event_type='Lock'")
                        if cursor.fetchone()[0]:
                            observed = True
                            break
                    time.sleep(.02)
                self.assertTrue(observed, 'No PostgreSQL user-row lock waiter observed')
            finally:
                self.release(tag)
            response = login.result(timeout=20)
            self.assertEqual(response['status'], 200)
            self.assertEqual(changed.result(timeout=20)['status'], 200)
        self.assertEqual(self.request(key=response['body']['token'])['status'], 401)
        print(json.dumps({'case': 'user_row_serialization', 'postgres_lock_wait_observed': observed}), flush=True)

    def test_office_manager_reset_racing_field_login_leaves_no_old_token(self):
        # Staff / Inspector Accounts: an office manager resets a field account's
        # password while that account is between its credential check and
        # token issue. The login must fail and no token may survive.
        from django.contrib.auth.models import User
        from rest_framework.authtoken.models import Token
        from api.models import UserProfile, ROLE_SANITATION
        UserProfile.objects.filter(user=self.user).update(sanitation_account_type='barangay_sanidad')
        manager = User.objects.create_user(self.prefix + '_manager', password=self.password)
        UserProfile.objects.create(user=manager, role=ROLE_SANITATION, sanitation_account_type='office')
        manager_key = Token.objects.create(user=manager).key
        tag = secrets.token_hex(16)
        with ThreadPoolExecutor(max_workers=1) as executor:
            call = executor.submit(self.login, endpoint=CONTEXT['endpoints'][0],
                headers={'X-Test-ID': tag, 'X-Test-Token-Hold': 'credential-checked'})
            try:
                self.await_marker(tag, 'credential-checked')
                self.assertEqual(self.password_change(key=manager_key, endpoint=CONTEXT['endpoints'][1])['status'], 200)
            finally:
                self.release(tag)
            result = call.result(timeout=20)
        self.assertEqual(result['status'], 401)
        self.assertFalse(Token.objects.filter(user=self.user).exists())
        self.assertEqual(self.request(key=self.token.key)['status'], 401)
        response = self.login(self.replacement)
        self.assertEqual(response['status'], 200)
        self.assertEqual(self.request(key=response['body']['token'])['status'], 200)

    def test_concurrent_wrong_reauth_attempts_cannot_exceed_the_limit(self):
        # Ten simultaneous wrong current_password attempts by one office manager,
        # spread over both workers: at most five are checked (403), the rest are
        # refused before checking (429), and the field account is never touched.
        from django.contrib.auth.models import User
        from rest_framework.authtoken.models import Token
        from api.models import LoginAdmissionBucket, UserProfile, ROLE_SANITATION
        from api.services.login_admission import REAUTH_LIMIT, reauth_key
        UserProfile.objects.filter(user=self.user).update(sanitation_account_type='barangay_sanidad')
        manager = User.objects.create_user(self.prefix + '_reauth', password=self.password)
        UserProfile.objects.create(user=manager, role=ROLE_SANITATION, sanitation_account_type='office')
        manager_key = Token.objects.create(user=manager).key
        before = (User.objects.get(pk=self.user.pk).password, self.token.key)

        def attempt(index):
            return self.request(f'/api/sanitation/staff/{self.user.pk}/set-password/', 'POST',
                                {'new_password': self.replacement, 'confirm_password': self.replacement,
                                 'current_password': 'wrong-' + str(index)}, key=manager_key,
                                endpoint=CONTEXT['endpoints'][index % 2])

        with ThreadPoolExecutor(max_workers=10) as executor:
            results = list(executor.map(attempt, range(10)))
        statuses = Counter(result['status'] for result in results)
        self.assertLessEqual(statuses[403], REAUTH_LIMIT)
        self.assertEqual(statuses[403] + statuses[429], 10, dict(statuses))
        self.assertGreaterEqual(statuses[429], 10 - REAUTH_LIMIT)
        bucket = LoginAdmissionBucket.objects.get(pk=reauth_key(manager.pk))
        self.assertLessEqual(len(bucket.entries), REAUTH_LIMIT)
        self.assertEqual(sum(entry['state'] == 'failed' for entry in bucket.entries), statuses[403])
        self.assertEqual((User.objects.get(pk=self.user.pk).password, Token.objects.get(user=self.user).key), before)
        self.assertEqual(self.request(key=self.token.key)['status'], 200)
        print(json.dumps({'case': 'reauth_concurrency', 'statuses': dict(statuses),
                          'bucket_entries': len(bucket.entries)}), flush=True)
