"""SEC-NEW-3: endpoint and bounded admission-state regressions.

Run only with a standalone isolated test runner, never ordinary project settings.
"""
from datetime import timedelta
from io import StringIO
import logging
import os
import secrets
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.core.management import call_command, CommandError
from django.db import DatabaseError
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import APIException
from rest_framework.test import APIClient


@override_settings(LOGIN_CLIENT_IP_MODE='direct', LOGIN_LOCAL_TEST_MODE=True)
class LoginAdmissionEndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.password = secrets.token_urlsafe(32)

    def login(self, username, password=None, **headers):
        return self.client.post('/api/auth/login/', {
            'username': username, 'password': password or self.password,
        }, format='json', REMOTE_ADDR='127.0.0.1', **headers)

    def test_account_failed_attempt_limit(self):
        codes = [self.login('synthetic_missing_account').status_code for _ in range(6)]
        self.assertEqual(codes, [401] * 5 + [429])

    def test_ip_failed_attempt_limit_across_accounts(self):
        codes = [self.login(f'synthetic_missing_{index}').status_code for index in range(31)]
        self.assertEqual(codes, [401] * 30 + [429])

    def test_aliases_share_failed_attempt_limit(self):
        names = ['sanitary_admin', 'sanitation_admin', 'SANITARY_ADMIN',
                 'SANITATION_ADMIN', 'sanitary_admin', 'sanitation_admin']
        codes = [self.login(name).status_code for name in names]
        self.assertEqual(codes, [401] * 5 + [429])

    def test_alias_fallback_still_authenticates(self):
        user = User.objects.create_user(username='sanitation_admin', password=self.password)
        response = self.login('sanitary_admin')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['user']['id'], user.pk)

    def test_invalid_authorization_header_does_not_preempt_credential_login(self):
        User.objects.create_user(username='synthetic_header_member', password=self.password)
        response = self.login('synthetic_header_member',
                              HTTP_AUTHORIZATION='Token ' + secrets.token_hex(20))
        self.assertEqual(response.status_code, 200)

    def test_credential_login_does_not_run_global_token_authentication(self):
        User.objects.create_user(username='synthetic_header_member', password=self.password)
        with patch('rest_framework.authentication.TokenAuthentication.authenticate', return_value=None) as token_auth:
            response = self.login('synthetic_header_member')
        self.assertEqual(response.status_code, 200)
        token_auth.assert_not_called()

    def test_success_does_not_clear_previous_failures(self):
        User.objects.create_user(username='synthetic_member', password=self.password)
        wrong = secrets.token_urlsafe(32)
        for _ in range(4):
            self.assertEqual(self.login('synthetic_member', wrong).status_code, 401)
        self.assertEqual(self.login('synthetic_member').status_code, 200)
        self.assertEqual(self.login('synthetic_member', wrong).status_code, 401)
        response = self.login('synthetic_member')
        self.assertEqual(response.status_code, 429)
        self.assertGreaterEqual(int(response['Retry-After']), 1)
        self.assertLessEqual(int(response['Retry-After']), 900)

    def test_unknown_account_and_wrong_password_are_indistinguishable(self):
        User.objects.create_user(username='synthetic_member', password=secrets.token_urlsafe(32))
        existing = self.login('synthetic_member')
        unknown = self.login('synthetic_unknown_member')
        self.assertEqual(existing.status_code, 401)
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(existing.data, unknown.data)

    def test_forwarded_headers_cannot_rotate_local_client_identity(self):
        codes = [self.login(f'synthetic_header_{index}',
                            HTTP_X_FORWARDED_FOR=f'203.0.113.{index + 1}',
                            HTTP_CF_CONNECTING_IP=f'198.51.100.{index + 1}').status_code
                 for index in range(31)]
        self.assertEqual(codes, [401] * 30 + [429])

    @override_settings(LOGIN_CLIENT_IP_MODE='unverified', LOGIN_LOCAL_TEST_MODE=False)
    def test_unverified_production_client_ip_fails_before_authentication(self):
        with patch('api.auth_views.authenticate') as authenticate:
            response = self.login('synthetic_member', HTTP_CF_CONNECTING_IP='203.0.113.1')
        self.assertEqual(response.status_code, 503)
        authenticate.assert_not_called()

    def test_reservation_failure_prevents_authentication(self):
        from api.services import login_admission
        with patch.object(login_admission, 'reserve', side_effect=login_admission.StorageUnavailable()), \
                patch('api.auth_views.authenticate') as authenticate:
            response = self.login('synthetic_member')
        self.assertEqual(response.status_code, 503)
        authenticate.assert_not_called()

    def test_credential_does_not_appear_in_response_or_logs(self):
        output = StringIO()
        handler = logging.StreamHandler(output)
        root = logging.getLogger()
        root.addHandler(handler)
        self.addCleanup(root.removeHandler, handler)
        response = self.login('synthetic_missing_member')
        self.assertTrue(self.password not in str(response.data) + output.getvalue(),
                        'A supplied credential appeared in response or logs')


class LoginAdmissionStateTests(TestCase):
    def service(self):
        from api.services import login_admission
        return login_admission

    def buckets(self):
        from api.models import LoginAdmissionBucket
        return LoginAdmissionBucket.objects

    def test_pending_capacity_is_reserved_before_outcome(self):
        service = self.service()
        reservations = [service.reserve('synthetic_member', f'192.0.2.{index + 1}') for index in range(5)]
        self.assertEqual(len(reservations), 5)
        with self.assertRaises(APIException) as error:
            service.reserve('synthetic_member', '192.0.2.20')
        self.assertEqual(error.exception.status_code, 429)

    def test_success_removes_only_its_own_reservation(self):
        service = self.service()
        failed = service.reserve('synthetic_member', '192.0.2.1')
        service.finalize(failed, False)
        succeeded = service.reserve('synthetic_member', '192.0.2.1')
        result = service.finalize(succeeded, True, on_success=lambda: 'synthetic-result')
        self.assertEqual(result, 'synthetic-result')
        for bucket in self.buckets().all():
            self.assertEqual(len(bucket.entries), 1)
            self.assertEqual(bucket.entries[0]['state'], 'failed')

    def test_exact_failure_window_boundary(self):
        service = self.service()
        started = timezone.now()
        with patch.object(service, '_database_now', return_value=started):
            for _ in range(5):
                reservation = service.reserve('synthetic_member', '192.0.2.1')
                service.finalize(reservation, False)
        with patch.object(service, '_database_now', return_value=started + timedelta(seconds=900) - timedelta(microseconds=1)):
            with self.assertRaises(APIException) as error:
                service.reserve('synthetic_member', '192.0.2.1')
            self.assertEqual(error.exception.status_code, 429)
        with patch.object(service, '_database_now', return_value=started + timedelta(seconds=900)):
            reservation = service.reserve('synthetic_member', '192.0.2.1')
        self.assertIsNotNone(reservation)

    def test_failure_window_starts_when_failure_is_recorded(self):
        service = self.service()
        started = timezone.now()
        with patch.object(service, '_database_now', return_value=started):
            reservations = [service.reserve('synthetic_member', '192.0.2.1') for _ in range(5)]
        with patch.object(service, '_database_now', return_value=started + timedelta(seconds=600)):
            for reservation in reservations:
                service.finalize(reservation, False)
        with patch.object(service, '_database_now', return_value=started + timedelta(seconds=900)):
            with self.assertRaises(APIException) as error:
                service.reserve('synthetic_member', '192.0.2.1')
            self.assertEqual(error.exception.status_code, 429)
        with patch.object(service, '_database_now', return_value=started + timedelta(seconds=1500)):
            self.assertIsNotNone(service.reserve('synthetic_member', '192.0.2.1'))

    def test_expired_late_success_does_not_execute_callback(self):
        service = self.service()
        started = timezone.now()
        with patch.object(service, '_database_now', return_value=started):
            reservation = service.reserve('synthetic_member', '192.0.2.1')
        callback = Mock()
        with patch.object(service, '_database_now', return_value=started + timedelta(seconds=900)):
            with self.assertRaises(APIException) as error:
                service.finalize(reservation, True, on_success=callback)
        self.assertEqual(error.exception.status_code, 503)
        callback.assert_not_called()

    def test_completed_reservation_cannot_be_replayed(self):
        service = self.service()
        reservation = service.reserve('synthetic_member', '192.0.2.1')
        service.finalize(reservation, False)
        callback = Mock()
        with self.assertRaises(APIException) as error:
            service.finalize(reservation, True, on_success=callback)
        self.assertEqual(error.exception.status_code, 503)
        callback.assert_not_called()

    def test_invalid_reservations_fail_before_success_callback(self):
        service = self.service()
        invalid = [None, service.Reservation('not-a-reservation-id', ('a:invalid', 'i:invalid')),
                   service.Reservation(secrets.token_hex(16), (1, 2))]
        for reservation in invalid:
            callback = Mock()
            with self.subTest(kind=type(reservation).__name__):
                with self.assertRaises(APIException) as error:
                    service.finalize(reservation, True, on_success=callback)
                self.assertEqual(error.exception.status_code, 503)
                callback.assert_not_called()

    def test_invalid_success_flag_cannot_issue_token(self):
        service = self.service()
        reservation = service.reserve('synthetic_member', '192.0.2.1')
        callback = Mock()
        with self.assertRaises(APIException) as error:
            service.finalize(reservation, 'true', on_success=callback)
        self.assertEqual(error.exception.status_code, 503)
        callback.assert_not_called()

    def test_missing_bucket_blocks_finalization(self):
        service = self.service()
        reservation = service.reserve('synthetic_member', '192.0.2.1')
        self.buckets().filter(pk=reservation.keys[0]).delete()
        callback = Mock()
        with self.assertRaises(APIException) as error:
            service.finalize(reservation, True, on_success=callback)
        self.assertEqual(error.exception.status_code, 503)
        callback.assert_not_called()

    def test_corrupt_state_is_not_reset(self):
        service = self.service()
        service.reserve('synthetic_member', '192.0.2.1')
        bucket = self.buckets().first()
        self.buckets().filter(pk=bucket.pk).update(entries={'unexpected': 'synthetic'})
        with self.assertRaises(APIException) as error:
            service.reserve('synthetic_member', '192.0.2.1')
        self.assertEqual(error.exception.status_code, 503)
        bucket.refresh_from_db()
        self.assertEqual(bucket.entries, {'unexpected': 'synthetic'})

    def test_bucket_identities_are_hmacs_without_raw_values(self):
        service = self.service()
        username, address = 'synthetic_member_identity', '192.0.2.123'
        service.reserve(username, address)
        for bucket in self.buckets().all():
            self.assertEqual(len(bucket.pk), 66)
            serialized = str(bucket.pk) + str(bucket.entries)
            self.assertTrue(username not in serialized and address not in serialized)

    def test_hmac_identity_is_stable_and_changes_with_application_secret(self):
        service = self.service()
        first = service.bucket_keys('synthetic_member', '192.0.2.1')
        self.assertEqual(first, service.bucket_keys('synthetic_member', '192.0.2.1'))
        with override_settings(SECRET_KEY=secrets.token_urlsafe(32)):
            rotated = service.bucket_keys('synthetic_member', '192.0.2.1')
        self.assertFalse(set(first) & set(rotated))

    def test_aliases_have_same_account_key(self):
        service = self.service()
        first = service.reserve('sanitary_admin', '192.0.2.1')
        second = service.reserve('SANITATION_ADMIN', '192.0.2.2')
        self.assertEqual(len(set(first.keys) & set(second.keys)), 1)

    def test_ordinary_case_sensitive_usernames_are_not_merged(self):
        service = self.service()
        first = service.reserve('SyntheticMember', '192.0.2.1')
        second = service.reserve('syntheticmember', '192.0.2.2')
        self.assertFalse(set(first.keys) & set(second.keys))

    def test_callback_failure_rolls_back_success_finalization(self):
        service = self.service()
        reservation = service.reserve('synthetic_member', '192.0.2.1')
        before = list(self.buckets().order_by('pk').values())
        def failed_callback():
            User.objects.create_user(username='synthetic_callback_side_effect')
            raise DatabaseError('Synthetic finalization failure')
        with self.assertRaises(APIException) as error:
            service.finalize(reservation, True, on_success=failed_callback)
        self.assertEqual(error.exception.status_code, 503)
        self.assertFalse(User.objects.filter(username='synthetic_callback_side_effect').exists())
        self.assertTrue(before == list(self.buckets().order_by('pk').values()))

    def test_cleanup_retains_active_reservations(self):
        service = self.service()
        started = timezone.now()
        with patch.object(service, '_database_now', return_value=started):
            service.reserve('synthetic_member', '192.0.2.1')
        with patch.object(service, '_database_now', return_value=started + timedelta(seconds=899)):
            self.assertEqual(service.cleanup_expired(), 0)
        self.assertEqual(self.buckets().count(), 2)

    def test_cleanup_removes_only_expired_buckets_and_is_bounded(self):
        service = self.service()
        started = timezone.now()
        with patch.object(service, '_database_now', return_value=started):
            service.reserve('synthetic_member', '192.0.2.1')
        with patch.object(service, '_database_now', return_value=started + timedelta(seconds=900)):
            self.assertEqual(service.cleanup_expired(limit=1), 1)
        self.assertEqual(self.buckets().count(), 1)

    def test_cleanup_command_rejects_invalid_limit_without_deletion(self):
        service = self.service()
        service.reserve('synthetic_member', '192.0.2.1')
        before = list(self.buckets().order_by('pk').values())
        output = StringIO()
        with self.assertRaises(CommandError):
            call_command('cleanup_login_admission', '--limit', '0', stdout=output)
        self.assertTrue(before == list(self.buckets().order_by('pk').values()))
        self.assertEqual(output.getvalue(), '')

    def test_stale_expiry_summary_cannot_delete_active_entries(self):
        service = self.service()
        started = timezone.now()
        with patch.object(service, '_database_now', return_value=started):
            service.reserve('synthetic_member', '192.0.2.1')
        self.buckets().update(expires_at=started - timedelta(seconds=1))
        with patch.object(service, '_database_now', return_value=started):
            try:
                service.cleanup_expired()
            except APIException as error:
                self.assertEqual(error.status_code, 503)
        self.assertEqual(self.buckets().count(), 2)


@override_settings(LOGIN_CLIENT_IP_MODE='direct', LOGIN_LOCAL_TEST_MODE=True)
class LoginClientIPTests(SimpleTestCase):
    def source(self, address='127.0.0.1', **headers):
        from api.services.login_client_ip import client_ip
        request = RequestFactory().post('/api/auth/login/', REMOTE_ADDR=address, **headers)
        return client_ip(request)

    def test_direct_socket_ignores_all_forwarded_headers(self):
        with patch.dict(os.environ, {}, clear=True):
            value = self.source(HTTP_X_FORWARDED_FOR='203.0.113.1',
                                HTTP_CF_CONNECTING_IP='198.51.100.2',
                                HTTP_X_REAL_IP='192.0.2.3')
        self.assertEqual(value, '127.0.0.1')

    def test_ipv4_mapped_ipv6_is_normalized(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.source('::ffff:192.0.2.1'), '192.0.2.1')

    def test_invalid_or_missing_socket_ip_fails_safely(self):
        for value in ['', 'not-an-address', '192.0.2.1, 192.0.2.2', 'fe80::1%arbitrary-zone']:
            with self.subTest(kind='invalid'), patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(APIException) as error:
                    self.source(value)
                self.assertEqual(error.exception.status_code, 503)

    def test_render_process_does_not_enable_unverified_header_trust(self):
        with patch.dict(os.environ, {'RENDER': 'true'}, clear=True):
            with self.assertRaises(APIException) as error:
                self.source(HTTP_CF_CONNECTING_IP='203.0.113.1')
        self.assertEqual(error.exception.status_code, 503)
