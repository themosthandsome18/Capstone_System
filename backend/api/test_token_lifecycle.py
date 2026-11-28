"""SEC-NEW-4 behavior tests; run only with isolated test settings."""
from datetime import timedelta
from io import StringIO
import logging
import secrets
from unittest.mock import patch

from asgiref.sync import async_to_sync, sync_to_async
from django.contrib.auth.forms import AdminPasswordChangeForm
from django.contrib.auth.hashers import PBKDF2PasswordHasher
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import DatabaseError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import ROLE_ADMIN, ROLE_RESORT, ROLE_SANITATION, ROLE_TOURIST, UserProfile


class FastUpgradeHasher(PBKDF2PasswordHasher):
    iterations = 2


@override_settings(LOGIN_CLIENT_IP_MODE='direct', LOGIN_LOCAL_TEST_MODE=True)
class TokenLifecycleTests(TestCase):
    def setUp(self):
        self.password = secrets.token_urlsafe(32)
        self.replacement = secrets.token_urlsafe(32)
        self.user = self.account('synthetic_token_user', ROLE_SANITATION)
        self.admin = self.account('synthetic_token_admin', ROLE_ADMIN)
        self.token = Token.objects.create(user=self.user)
        self.admin_token = Token.objects.create(user=self.admin)
        self.client = APIClient()

    def account(self, username, role):
        user = User.objects.create_user(username=username, password=self.password)
        UserProfile.objects.create(user=user, role=role)
        return user

    def resource(self, key=None):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION='Token ' + (key or self.token.key))
        return client.get('/api/auth/me/')

    def login(self, password=None):
        return self.client.post('/api/auth/login/', {
            'username': self.user.username, 'password': password or self.password,
        }, format='json', REMOTE_ADDR='127.0.0.1')

    def expire(self, age=timedelta(hours=25)):
        Token.objects.filter(pk=self.token.pk).update(created=timezone.now() - age)
        self.token.refresh_from_db()

    def test_expired_token_is_rejected(self):
        self.expire()
        self.assertEqual(self.resource().status_code, 401)

    def test_sanitation_password_api_revokes_existing_token(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.admin_token.key)
        # Passwords are set through set-password (PATCH no longer accepts them).
        response = self.client.post(f'/api/sanitation/staff/{self.user.pk}/set-password/', {
            'new_password': self.replacement, 'confirm_password': self.replacement,
            'current_password': self.password}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Token.objects.filter(user=self.user).exists())
        self.assertEqual(self.resource().status_code, 401)

    def test_admin_password_form_revokes_existing_token(self):
        form = AdminPasswordChangeForm(self.user, {
            'password1': self.replacement, 'password2': self.replacement,
            'usable_password': 'true',
        })
        self.assertTrue(form.is_valid(), 'Synthetic admin password form rejected')
        form.save()
        self.assertFalse(Token.objects.filter(user=self.user).exists())
        self.assertEqual(self.resource().status_code, 401)

    def test_changepassword_revokes_existing_token(self):
        output = StringIO()
        with patch('django.contrib.auth.management.commands.changepassword.Command._get_pass',
                   return_value=self.replacement):
            call_command('changepassword', self.user.username, stdout=output)
        self.assertFalse(Token.objects.filter(user=self.user).exists())
        self.assertTrue(self.replacement not in output.getvalue(), 'Command exposed password')

    def test_fresh_token_is_accepted(self):
        self.assertEqual(self.resource().status_code, 200)

    def test_generator_update_fields_password_save_revokes(self):
        self.user.set_password(self.replacement)
        self.user.save(update_fields=iter(['password']))
        current = User.objects.get(pk=self.user.pk)
        self.assertTrue(current.check_password(self.replacement))
        self.assertFalse(Token.objects.filter(user=self.user).exists())

    def test_registration_issues_fresh_valid_token_without_last_login(self):
        username = 'synthetic_registration_' + secrets.token_hex(8)
        response = self.client.post('/api/auth/register/', {
            'username': username, 'password': self.password, 'first_name': 'Synthetic',
        }, format='json')
        self.assertEqual(response.status_code, 201)
        registered = User.objects.get(username=username)
        self.assertIsNone(registered.last_login)
        token = Token.objects.get(user=registered)
        self.assertTrue(response.data['token'] == token.key)
        self.assertLess(timezone.now() - token.created, timedelta(minutes=1))
        self.assertEqual(self.resource(token.key).status_code, 200)

    def test_exact_twenty_four_hour_boundary(self):
        from api.services import token_lifecycle
        started = timezone.now()
        Token.objects.filter(pk=self.token.pk).update(created=started)
        with patch.object(token_lifecycle, 'token_now', return_value=started + timedelta(hours=24) - timedelta(microseconds=1)):
            self.assertEqual(self.resource().status_code, 200)
        with patch.object(token_lifecycle, 'token_now', return_value=started + timedelta(hours=24)):
            self.assertEqual(self.resource().status_code, 401)

    def test_requests_do_not_slide_token_creation_time(self):
        created = self.token.created
        self.assertEqual(self.resource().status_code, 200)
        self.assertEqual(self.resource().status_code, 200)
        self.token.refresh_from_db()
        self.assertEqual(self.token.created, created)

    def test_login_reuses_still_valid_token_without_sliding(self):
        original_created = self.token.created
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['token'] == self.token.key, 'Valid shared token replaced')
        self.token.refresh_from_db()
        self.assertEqual(self.token.created, original_created)

    def test_login_replaces_expired_token(self):
        self.expire()
        old_key = self.token.key
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['token'] != old_key, 'Expired token reused')
        self.assertEqual(self.resource(old_key).status_code, 401)
        self.assertEqual(self.resource(response.data['token']).status_code, 200)
        self.assertEqual(Token.objects.filter(user=self.user).count(), 1)

    def test_persisted_password_change_revokes_two_device_sessions(self):
        old_key = self.token.key
        self.user.set_password(self.replacement)
        self.user.save()
        for _device in ('synthetic_a', 'synthetic_b'):
            self.assertEqual(self.resource(old_key).status_code, 401)
        self.assertEqual(self.login().status_code, 401)
        response = self.login(self.replacement)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.resource(response.data['token']).status_code, 200)

    def test_update_fields_password_is_revoked(self):
        self.user.set_password(self.replacement)
        self.user.save(update_fields=['password'])
        self.assertFalse(Token.objects.filter(user=self.user).exists())

    def test_unpersisted_password_change_does_not_revoke(self):
        self.user.set_password(self.replacement)
        self.assertTrue(Token.objects.filter(user=self.user).exists())
        self.assertEqual(self.resource().status_code, 200)

    def test_excluded_password_field_does_not_revoke(self):
        self.user.set_password(self.replacement)
        self.user.first_name = 'Synthetic'
        self.user.save(update_fields=['first_name'])
        self.assertTrue(Token.objects.filter(user=self.user).exists())
        self.assertEqual(self.resource().status_code, 200)

    def test_unrelated_user_saves_keep_token(self):
        self.user.first_name = 'Synthetic'
        self.user.save()
        self.user.last_name = 'Person'
        self.user.save(update_fields=['last_name'])
        self.assertTrue(Token.objects.filter(user=self.user).exists())
        self.assertEqual(self.resource().status_code, 200)

    def test_password_change_rollback_restores_token_and_password(self):
        try:
            with transaction.atomic():
                self.user.set_password(self.replacement)
                self.user.save()
                raise DatabaseError('Synthetic rollback')
        except DatabaseError:
            pass
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.password))
        self.assertTrue(Token.objects.filter(user=self.user).exists())

    def test_unauthorized_password_change_preserves_target(self):
        outsider = self.account('synthetic_token_outsider', ROLE_TOURIST)
        key = Token.objects.create(user=outsider).key
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + key)
        before = User.objects.get(pk=self.user.pk).password
        response = self.client.patch(f'/api/sanitation/staff/{self.user.pk}/',
                                    {'password': self.replacement}, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertTrue(User.objects.get(pk=self.user.pk).password == before)
        self.assertTrue(Token.objects.filter(user=self.user).exists())

    def test_resort_staff_password_api_revokes(self):
        target = self.account('synthetic_token_resort', ROLE_RESORT)
        Token.objects.create(user=target)
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.admin_token.key)
        response = self.client.patch(f'/api/resort-staff/{target.pk}/',
                                    {'password': self.replacement}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Token.objects.filter(user=target).exists())

    def test_logout_revokes_shared_token(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.token.key)
        self.assertEqual(self.client.post('/api/auth/logout/').status_code, 204)
        self.assertEqual(self.resource().status_code, 401)

    def test_stale_authenticated_snapshot_cannot_issue_token(self):
        from rest_framework.exceptions import AuthenticationFailed
        from api.services.token_lifecycle import issue_token_for
        stale = User.objects.get(pk=self.user.pk)
        fresh = User.objects.get(pk=self.user.pk)
        fresh.set_password(self.replacement)
        fresh.save()
        with self.assertRaises(AuthenticationFailed):
            issue_token_for(stale, record_login=True)
        self.assertFalse(Token.objects.filter(user=self.user).exists())

    def test_stale_login_snapshot_returns_401_and_retains_pending_admission(self):
        from api.models import LoginAdmissionBucket
        stale = User.objects.get(pk=self.user.pk)
        current = User.objects.get(pk=self.user.pk)
        current.set_password(self.replacement)
        current.save(update_fields=['password'])
        with patch('api.auth_views.authenticate', return_value=stale):
            response = self.login()
        self.assertEqual(response.status_code, 401)
        self.assertNotIn('token', response.data)
        self.assertFalse(Token.objects.filter(user=self.user).exists())
        histories = list(LoginAdmissionBucket.objects.values_list('entries', flat=True))
        self.assertEqual(len(histories), 2)
        self.assertTrue(all(len(entries) == 1 and entries[0]['state'] == 'pending' for entries in histories))
        self.assertEqual(len({entries[0]['id'] for entries in histories}), 1)

    def test_valid_shared_token_reuse_after_unrelated_save(self):
        from api.services.token_lifecycle import issue_token_for
        self.user.first_name = 'Synthetic'
        self.user.save(update_fields=['first_name'])
        current, token = issue_token_for(self.user)
        self.assertEqual(current.pk, self.user.pk)
        self.assertTrue(token.key == self.token.key)

    def test_production_login_restriction_is_preserved(self):
        with override_settings(LOGIN_CLIENT_IP_MODE='unverified', LOGIN_LOCAL_TEST_MODE=False):
            self.assertEqual(self.login().status_code, 503)

    def test_authentication_storage_error_returns_generic_503(self):
        with patch('rest_framework.authentication.TokenAuthentication.authenticate_credentials',
                   side_effect=DatabaseError('synthetic-storage-detail')):
            response = self.resource()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('synthetic-storage-detail', str(response.data))

    def test_issuance_storage_error_never_returns_token(self):
        with patch('api.services.token_lifecycle._lock_user',
                   side_effect=DatabaseError('synthetic-storage-detail')):
            response = self.login()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('token', response.data)
        self.assertNotIn('synthetic-storage-detail', str(response.data))

    def test_no_credentials_in_lifecycle_logs(self):
        output = StringIO()
        handler = logging.StreamHandler(output)
        root = logging.getLogger()
        old_level = root.level
        root.setLevel(logging.DEBUG)
        root.addHandler(handler)
        try:
            self.expire()
            self.assertEqual(self.resource().status_code, 401)
            self.assertEqual(self.login().status_code, 200)
        finally:
            root.removeHandler(handler)
            root.setLevel(old_level)
        self.assertTrue(all(value not in output.getvalue() for value in (self.password, self.replacement, self.token.key)),
                        'Lifecycle logging exposed credentials')

    def legacy_hash(self):
        # Disposable legacy-cost fixture; direct mutation is not a supported password workflow.
        encoded = FastUpgradeHasher().encode(self.password, secrets.token_hex(12), iterations=1)
        User.objects.filter(pk=self.user.pk).update(password=encoded)
        self.user.refresh_from_db()

    @override_settings(PASSWORD_HASHERS=['api.test_token_lifecycle.FastUpgradeHasher'])
    def test_equivalent_automatic_rehash_keeps_existing_token(self):
        self.legacy_hash()
        before = self.user.password
        self.assertTrue(self.user.check_password(self.password))
        self.user.refresh_from_db()
        self.assertTrue(self.user.password != before, 'Hasher did not actually upgrade')
        self.assertTrue(Token.objects.filter(user=self.user).exists(), 'Equivalent rehash revoked shared session')

    @override_settings(PASSWORD_HASHERS=['api.test_token_lifecycle.FastUpgradeHasher'])
    def test_concurrent_password_change_is_not_overwritten_by_stale_rehash(self):
        self.legacy_hash()
        stale = User.objects.get(pk=self.user.pk)
        original_save = stale.save

        def racing_save(*args, **kwargs):
            current = User.objects.get(pk=self.user.pk)
            current.set_password(self.replacement)
            current.save(update_fields=['password'])
            return original_save(*args, **kwargs)

        stale.save = racing_save
        self.assertFalse(stale.check_password(self.password), 'Stale credential check accepted after password change')
        current = User.objects.get(pk=self.user.pk)
        self.assertTrue(current.check_password(self.replacement), 'Stale rehash overwrote the new password')
        self.assertFalse(current.check_password(self.password))

    @override_settings(PASSWORD_HASHERS=['api.test_token_lifecycle.FastUpgradeHasher'])
    def test_equivalent_async_rehash_keeps_existing_token(self):
        self.legacy_hash()
        self.assertTrue(async_to_sync(self.user.acheck_password)(self.password))
        self.assertTrue(Token.objects.filter(user=self.user).exists())

    @override_settings(PASSWORD_HASHERS=['api.test_token_lifecycle.FastUpgradeHasher'])
    def test_async_stale_rehash_cannot_overwrite_new_password(self):
        self.legacy_hash()
        stale = User.objects.get(pk=self.user.pk)
        original_asave = stale.asave

        def change_password():
            current = User.objects.get(pk=self.user.pk)
            current.set_password(self.replacement)
            current.save(update_fields=['password'])

        async def racing_asave(*args, **kwargs):
            await sync_to_async(change_password, thread_sensitive=True)()
            return await original_asave(*args, **kwargs)

        stale.asave = racing_asave
        self.assertFalse(async_to_sync(stale.acheck_password)(self.password))
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password(self.replacement))
