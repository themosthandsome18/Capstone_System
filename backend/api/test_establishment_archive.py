"""Establishment archive instead of delete (owner decision 2026-11-30): real loopback HTTP.

Archive / restore (admin, Sanitation head, Office only), idempotent, audited; while archived the
record is read-only (409 establishment_archived, nothing written) and left out of current lists
and counts, its history stays viewable; drafts and renewals are frozen until it is restored; the
Establishment Portal shows the closed message; public permit verification says it is not valid;
renewals can no longer be hard-deleted. Synthetic data only.
"""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import skipUnless
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from cryptography.fernet import Fernet
from django.apps import apps
from django.contrib.auth.models import Group, User
from django.core.cache import caches
from django.core.management import call_command
from django.db import connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import LiveServerTestCase, TransactionTestCase, override_settings
from django.urls import include, path
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (
    ActivityLog, Notification, Resort, SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection,
    SanitaryInspectionChecklistItem, SanitaryPermitRenewal, SanitaryRequirement, UserProfile,
)
from api.services.establishment_archive import (
    ESTABLISHMENT_ARCHIVED_CODE, PERMIT_VERIFY_CLOSED_MESSAGE, PORTAL_CLOSED_MESSAGE,
)
from api.services.staff_accounts import HEAD_GROUP_NAME
from api.services.tracking_codes import hash_tracking_code, normalize_tracking_code

# The owned-PostgreSQL runner serves a restricted URLconf; the race tests use the real API routes.
urlpatterns = [path('api/', include('api.urls'))]

KEY = 'synthetic-archive-hmac-key'
ENC_KEY = Fernet.generate_key().decode()
CODE = 'MBN-7KQ4-XP2M'
BASE = '/api/sanitation/establishments/'
PORTAL = '/api/mobile/sanitation/establishment-status/'
VERIFY = '/api/mobile/sanitation/permits/verify/'
# The 14 keys the installed APK 1.2.7+17 reads from the portal (plus inspection_result).
PORTAL_KEYS = {'business_name', 'business_type', 'barangay', 'permit_number', 'permit_status',
               'permit_status_label', 'permit_expiry_date', 'days_left', 'is_expired', 'renewal_notice',
               'expired_notice', 'suspended_notice', 'requirements', 'requirements_note'}


class ArchiveFixture:
    def build(self):
        caches['throttle'].clear()
        self.today = timezone.localdate()
        self.users = {}
        for name, role, kind in (('admin', 'admin', ''), ('head', 'sanitation', 'office'),
                                 ('office', 'sanitation', 'office'), ('field', 'sanitation', 'establishment_inspector'),
                                 ('unclassified', 'sanitation', ''), ('tourism', 'tourism', '')):
            user = User.objects.create_user(f'syn_arch_{name}', first_name=name.title(), last_name='Synthetic')
            UserProfile.objects.update_or_create(user=user, defaults={'role': role, 'sanitation_account_type': kind})
            self.users[name] = user
        self.users['head'].groups.add(Group.objects.get_or_create(name=HEAD_GROUP_NAME)[0])
        self.kind = SanitaryBusinessType.objects.create(name='Synthetic archive type', inspection_frequency='Annual')
        SanitaryRequirement.objects.create(business_type=self.kind, permit_size='sp', requirement_name='Requirement A')
        self.record = self.establishment('Synthetic Archived Bakery', 'SYN-ARCH-001', tracking=True)
        self.other = self.establishment('Synthetic Active Cafe', 'SYN-ACT-002')
        self.draft = SanitaryInspection.objects.create(
            establishment=self.record, inspector_name='Synthetic', inspection_date=self.today, is_draft=True,
            base_inspection_known_empty=True, expected_requirement_catalogue=None)
        self.draft.checklist_items.create(requirement_name='Requirement A', is_complied=True)
        self.renewal = SanitaryPermitRenewal.objects.create(
            renewal_id='SYN-ARCH-RNW', establishment=self.record, permit_number='SYN-ARCH-001',
            expiration_date=self.today + timedelta(days=10), stage='notice_sent')

    def establishment(self, name, permit, tracking=False):
        return SanitaryEstablishment.objects.create(
            business_name=name, owner_name='Synthetic Owner', business_type=self.kind, permit_size='sp',
            barangay='Daungan', address='Synthetic St', permit_number=permit, permit_status='active',
            permit_issued_date=self.today - timedelta(days=300), permit_expiry_date=self.today + timedelta(days=20),
            compliance_status='good_standing', latitude=14.19, longitude=121.73,
            tracking_code_hash=(hash_tracking_code(normalize_tracking_code(CODE), KEY) if tracking else None))

    def snapshot(self):
        return [list(model.objects.order_by('pk').values()) for model in (
            SanitaryEstablishment, SanitaryInspection, SanitaryInspectionChecklistItem, SanitaryPermitRenewal,
            ActivityLog, Notification, Resort)]


@override_settings(USE_SEED_DATA=False, TRACKING_CODE_KEY=KEY, TRACKING_CODE_ENCRYPTION_KEY=ENC_KEY)
class EstablishmentArchiveHTTPTests(ArchiveFixture, LiveServerTestCase):
    host = '127.0.0.1'

    def setUp(self):
        self.build()
        self.tokens = {name: Token.objects.create(user=user).key for name, user in self.users.items()}

    def http(self, method, path, body=None, user='office', authenticated=True):
        headers = {'Content-Type': 'application/json'}
        if authenticated and user:
            headers['Authorization'] = 'Token ' + self.tokens[user]
        request = Request(self.live_server_url + path, method=method, headers=headers,
                          data=None if body is None else json.dumps(body).encode())
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            try:
                return response.status, (json.loads(raw) if raw else None)
            except ValueError:
                self.fail(f'{method} {path} -> {response.status}, not JSON: {raw[:200]!r}')

    def archive(self, user='office', reason=None, pk=None):
        body = {} if reason is None else {'reason': reason}
        return self.http('POST', f'{BASE}{pk or self.record.pk}/archive/', body, user)

    def restore(self, user='office', pk=None):
        return self.http('POST', f'{BASE}{pk or self.record.pk}/unarchive/', {}, user)

    def assert_archived_refusal(self, method, path, body=None, user='office'):
        before = self.snapshot()
        status, data = self.http(method, path, body, user)
        self.assertEqual(status, 409, (path, data))
        self.assertEqual(data['code'], ESTABLISHMENT_ARCHIVED_CODE, data)
        self.assertEqual(self.snapshot(), before, path)

    # -- archive and restore --------------------------------------------------------------

    def test_archive_and_restore_are_audited_and_idempotent(self):
        for user in ('admin', 'head', 'office'):
            with self.subTest(user=user):
                status, data = self.archive(user, reason='  Closed for good  ')
                self.assertEqual(status, 200, data)
                self.assertEqual((data['is_archived'], data['archive_reason']), (True, 'Closed for good'))
                self.assertEqual(data['archived_by_name'], f'{user.title()} Synthetic')
                stored = SanitaryEstablishment.objects.get(pk=self.record.pk)
                first_at = stored.archived_at
                self.assertIsNotNone(first_at)
                logs = ActivityLog.objects.count()
                status, data = self.archive(user, reason='another reason')  # twice: nothing changes
                self.assertEqual(status, 200, data)
                stored = SanitaryEstablishment.objects.get(pk=self.record.pk)
                self.assertEqual((stored.archived_at, stored.archive_reason), (first_at, 'Closed for good'))
                self.assertEqual(ActivityLog.objects.count(), logs)
                status, data = self.restore(user)
                self.assertEqual(status, 200, data)
                self.assertEqual((data['is_archived'], data['archived_at'], data['archived_by_name'], data['archive_reason']),
                                 (False, None, '', ''))
                logs = ActivityLog.objects.count()
                self.assertEqual(self.restore(user)[0], 200)
                self.assertEqual(ActivityLog.objects.count(), logs)
        labels = list(ActivityLog.objects.filter(record_type='SanitaryEstablishment').values_list('record_label', flat=True))
        self.assertEqual(labels.count('Establishment archived: Synthetic Archived Bakery (reason: Closed for good)'), 3)
        self.assertEqual(labels.count('Establishment restored: Synthetic Archived Bakery'), 3)

    def test_archive_writes_only_the_archive_columns(self):
        before = SanitaryEstablishment.objects.filter(pk=self.record.pk).values().get()
        self.assertEqual(self.archive(reason=None)[0], 200)
        after = SanitaryEstablishment.objects.filter(pk=self.record.pk).values().get()
        changed = {key for key in before if before[key] != after[key]}
        self.assertEqual(changed, {'is_archived', 'archived_at', 'archived_by_id'})
        self.assertEqual(after['archive_reason'], '')

    def test_only_admin_head_and_office_may_archive_or_restore(self):
        for user, expected in (('field', 403), ('unclassified', 403), ('tourism', 403)):
            for action in (self.archive, self.restore):
                with self.subTest(user=user, action=action.__name__):
                    before = self.snapshot()
                    self.assertEqual(action(user)[0], expected)
                    self.assertEqual(self.snapshot(), before)
        before = self.snapshot()
        self.assertEqual(self.http('POST', f'{BASE}{self.record.pk}/archive/', {}, authenticated=False)[0], 401)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.archive(pk=999999)[0], 404)
        self.assertEqual(self.http('GET', f'{BASE}{self.record.pk}/archive/')[0], 405)

    def test_the_reason_is_optional_text_of_at_most_500_characters(self):
        for bad in (5, ['x'], {'a': 1}, 'x' * 501):
            with self.subTest(reason=str(bad)[:20]):
                before = self.snapshot()
                self.assertEqual(self.archive(reason=bad)[0], 400)
                self.assertEqual(self.snapshot(), before)
        status, data = self.archive(reason='x' * 500)
        self.assertEqual((status, len(data['archive_reason'])), (200, 500))

    # -- read-only while archived -------------------------------------------------------

    def test_every_write_is_refused_while_archived_and_viewing_still_works(self):
        resort = Resort.objects.create(resort_id=9101, resort_name='Synthetic Resort', type='Beach Resort',
                                       location='Synthetic', short_description='s', access='Land',
                                       latitude=14.1, longitude=121.7, with_mayors_permit=True)
        self.assertEqual(self.archive(reason='closed')[0], 200)
        pk = self.record.pk
        inspection = {'establishment': pk, 'inspection_date': self.today.isoformat(), 'base_inspection_id': None,
                      'findings': '', 'remarks': '',
                      'checklist_items': [{'requirement_name': 'Requirement A', 'is_complied': True, 'notes': ''}]}
        for method, path, body in (
            ('PATCH', f'{BASE}{pk}/', {'business_name': 'Renamed'}),
            ('PUT', f'{BASE}{pk}/', {'business_name': 'Renamed', 'owner_name': 'X', 'business_type': self.kind.pk,
                                     'barangay': 'Daungan', 'address': 'X'}),
            ('PATCH', f'{BASE}{pk}/', {'latitude': 14.2, 'longitude': 121.8}),
            ('POST', '/api/sanitation/inspections/', {**inspection, 'is_draft': True}),
            ('POST', '/api/sanitation/inspections/', {**inspection, 'is_draft': False}),
            ('POST', '/api/mobile/sanitation/inspections/', {**inspection, 'is_draft': True}),
            ('PATCH', f'/api/sanitation/inspections/{self.draft.pk}/', {'findings': 'edited'}),
            ('PATCH', f'/api/sanitation/inspections/{self.draft.pk}/', {
                'is_draft': False, 'base_inspection_id': None,
                'checklist_items': [{'id': self.draft.checklist_items.get().pk, 'requirement_name': 'Requirement A',
                                     'is_complied': True, 'notes': ''}]}),
            ('POST', '/api/sanitation/renewals/', {'renewal_id': 'SYN-NEW', 'establishment': pk,
                                                   'permit_number': 'SYN-ARCH-001', 'expiration_date': '2027-01-01'}),
            ('PATCH', f'/api/sanitation/renewals/{self.renewal.pk}/', {'action': 'advance_stage'}),
            ('PATCH', f'/api/sanitation/renewals/{self.renewal.pk}/', {'action': 'mark_paid'}),
            ('PATCH', f'/api/sanitation/renewals/{self.renewal.pk}/', {'remarks': 'edited'}),
            ('POST', f'{BASE}{pk}/tracking-code/', {}),
            ('POST', f'{BASE}{pk}/tracking-code/reset/', {'confirm': True}),
            ('POST', f'{BASE}{pk}/enforcement-stage/', {'stage': 'warning', 'expected_previous_stage': ''}),
            ('POST', f'/api/sanitation/tourism-resorts/{resort.pk}/link/', {'establishment_id': pk, 'confirm': True}),
        ):
            with self.subTest(method=method, path=path, body=str(body)[:40]):
                self.assert_archived_refusal(method, path, body)
        # Viewing stays allowed.
        for path in (f'{BASE}{pk}/', f'{BASE}{pk}/requirement-state/', '/api/sanitation/inspections/',
                     f'/api/sanitation/inspections/{self.draft.pk}/', f'/api/sanitation/renewals/{self.renewal.pk}/'):
            with self.subTest(view=path):
                self.assertEqual(self.http('GET', path)[0], 200)
        # A draft of an archived establishment can still be deleted (owner decision).
        self.assertEqual(self.http('DELETE', f'/api/sanitation/inspections/{self.draft.pk}/')[0], 204)

    def test_front_photo_upload_is_refused_before_storage(self):
        self.assertEqual(self.archive()[0], 200)
        boundary = 'synthetic'
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="a.png"\r\n'
                f'Content-Type: image/png\r\n\r\nnot-an-image\r\n--{boundary}--\r\n').encode()
        request = Request(self.live_server_url + f'{BASE}{self.record.pk}/front-photo/', method='PUT', data=body,
                          headers={'Content-Type': f'multipart/form-data; boundary={boundary}',
                                   'Authorization': 'Token ' + self.tokens['office']})
        before = self.snapshot()
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            self.assertEqual(response.status, 409)
            self.assertEqual(json.loads(response.read())['code'], ESTABLISHMENT_ARCHIVED_CODE)
        self.assertEqual(self.snapshot(), before)

    def test_frozen_draft_and_renewal_continue_after_restore(self):
        self.assertEqual(self.archive()[0], 200)
        self.assertEqual(self.restore()[0], 200)
        status, data = self.http('PATCH', f'/api/sanitation/renewals/{self.renewal.pk}/', {'action': 'advance_stage'})
        self.assertEqual((status, data['stage']), (200, 'application_filed'))
        status, data = self.http('PATCH', f'/api/sanitation/inspections/{self.draft.pk}/', {'findings': 'continued'})
        self.assertEqual((status, data['findings']), (200, 'continued'))
        self.assertEqual(self.http('PATCH', f'{BASE}{self.record.pk}/', {'remarks': 'open again'})[0], 200)

    def test_unlink_still_works_for_an_archived_establishment(self):
        resort = Resort.objects.create(resort_id=9102, resort_name='Synthetic Linked', type='Beach Resort',
                                       location='Synthetic', short_description='s', access='Land',
                                       latitude=14.1, longitude=121.7, with_mayors_permit=True)
        status, data = self.http('POST', f'/api/sanitation/tourism-resorts/{resort.pk}/link/',
                                 {'establishment_id': self.record.pk, 'confirm': True})
        self.assertEqual(status, 200, data)
        self.assertEqual(self.archive()[0], 200)
        status, rows = self.http('GET', '/api/sanitation/tourism-resorts/')
        linked = [row for row in rows if row['resort_id'] == resort.pk][0]['sanitation_establishment']
        self.assertEqual((linked['id'], linked['is_archived']), (self.record.pk, True))
        status, data = self.http('POST', f'/api/sanitation/tourism-resorts/{resort.pk}/unlink/', {'confirm': True})
        self.assertEqual((status, data['sanitation_establishment']), (200, None))

    # -- current lists and counts leave archived out; history stays --------------------

    def test_current_lists_and_counts_exclude_archived_and_history_stays(self):
        SanitaryInspection.objects.create(establishment=self.record, inspector_name='Synthetic', is_draft=False,
                                          inspection_date=self.today - timedelta(days=400),
                                          next_due_date=self.today + timedelta(days=3),
                                          finalized_at=timezone.now())
        self.assertEqual(self.archive()[0], 200)
        status, dashboard = self.http('GET', '/api/sanitation/dashboard/')
        self.assertEqual(dashboard['summary']['totalEstablishments'], 1)
        self.assertEqual([row['id'] for row in dashboard['recentActivity']], [self.other.pk])
        self.assertEqual(dashboard['alerts']['renewals'], [])
        self.assertEqual(dashboard['alerts']['upcomingInspections'], [])
        status, permits = self.http('GET', '/api/sanitation/permits/')
        self.assertEqual(([row['id'] for row in permits['rows']], permits['summary']['active']), ([self.other.pk], 1))
        status, reports = self.http('GET', '/api/sanitation/reports/?include_questions=false')
        self.assertEqual(reports['summary']['totalEstablishments'], 1)
        status, submissions = self.http('GET', '/api/sanitation/submissions/')
        self.assertEqual(([row['id'] for row in submissions['rows']], submissions['summary']['all']), ([self.other.pk], 1))
        status, renewals = self.http('GET', '/api/sanitation/renewals/')
        self.assertEqual(renewals['summary']['totalRenewals'], 0)
        self.assertEqual(renewals['summary']['dueForRenewal'], 0)
        # History stays: the renewal row is listed (flagged), the establishment and inspections too.
        self.assertEqual([(row['renewal_id'], row['establishment_is_archived']) for row in renewals['rows']],
                         [('SYN-ARCH-RNW', True)])
        status, establishments = self.http('GET', BASE)
        self.assertEqual({row['id']: row['is_archived'] for row in establishments},
                         {self.record.pk: True, self.other.pk: False})
        status, inspections = self.http('GET', '/api/sanitation/inspections/')
        self.assertEqual({row['establishment'] for row in inspections}, {self.record.pk})
        # Tourism link candidates: never an archived establishment (search and browse).
        status, found = self.http('GET', '/api/sanitation/tourism-resorts/establishment-candidates/?q=Synthetic')
        self.assertEqual([row['id'] for row in found], [self.other.pk])

    def test_the_staff_app_gets_no_archived_establishment_or_its_inspections(self):
        SanitaryInspection.objects.create(establishment=self.record, inspector_name='Synthetic', is_draft=False,
                                          inspection_date=self.today, next_due_date=self.today + timedelta(days=2),
                                          finalized_at=timezone.now())
        status, before = self.http('GET', '/api/mobile/sanitation/staff-bootstrap/')
        self.assertIn(self.record.pk, [row['id'] for row in before['establishments']])
        old_keys = set(before['establishments'][0])
        self.assertEqual(self.archive()[0], 200)
        status, data = self.http('GET', '/api/mobile/sanitation/staff-bootstrap/')
        self.assertEqual(status, 200)
        self.assertEqual([row['id'] for row in data['establishments']], [self.other.pk])
        self.assertNotIn(self.record.pk, [row['establishment'] for row in data['inspections']])
        self.assertEqual(set(data['establishments'][0]), old_keys)  # the APK's row shape is unchanged
        self.assertNotIn('Synthetic Archived Bakery', json.dumps(data['notifications']))

    def test_due_notifications_leave_archived_out(self):
        SanitaryInspection.objects.create(establishment=self.record, inspector_name='Synthetic', is_draft=False,
                                          inspection_date=self.today, next_due_date=self.today + timedelta(days=2),
                                          finalized_at=timezone.now())
        self.assertEqual(self.archive()[0], 200)
        call_command('evaluate_due_notifications', verbosity=0)
        # Due notices only (the archive's own notice names the record, as it should).
        text = json.dumps(list(Notification.objects.filter(
            notification_type__in=('permit_due', 'inspection_due')).values('title', 'message')))
        self.assertNotIn('Synthetic Archived Bakery', text)
        self.assertIn('Synthetic Active Cafe', text)

    # -- the public sides ---------------------------------------------------------------

    def test_the_portal_shows_the_closed_message_in_the_shape_the_old_app_reads(self):
        status, active = self.http('POST', PORTAL, {'code': CODE}, authenticated=False)
        self.assertEqual((status, active['permit_status']), (200, 'active'))
        self.assertEqual(self.archive()[0], 200)
        status, closed = self.http('POST', PORTAL, {'code': CODE}, authenticated=False)
        self.assertEqual(status, 200, closed)
        self.assertLessEqual(PORTAL_KEYS, set(closed))
        self.assertNotIn('inspection_result', closed)  # the old app then hides the result card
        self.assertEqual((closed['permit_status'], closed['permit_status_label']), ('closed', 'Closed'))
        self.assertEqual((closed['permit_expiry_date'], closed['days_left'], closed['is_expired']), (None, None, False))
        self.assertEqual((closed['renewal_notice'], closed['expired_notice']), (None, None))
        self.assertEqual(closed['suspended_notice'], PORTAL_CLOSED_MESSAGE)
        self.assertEqual((closed['closed_notice'], closed['is_closed']), (PORTAL_CLOSED_MESSAGE, True))
        self.assertEqual((closed['requirements'], closed['requirements_note']), ([], PORTAL_CLOSED_MESSAGE))
        self.assertNotIn('Synthetic Owner', json.dumps(closed))

    def test_public_permit_verification_says_not_valid(self):
        status, data = self.http('GET', f'{VERIFY}?code=SYN-ARCH-001', authenticated=False)
        self.assertEqual((status, data['verified']), (200, True))
        self.assertEqual(self.archive()[0], 200)
        status, data = self.http('GET', f'{VERIFY}?code=SYN-ARCH-001', authenticated=False)
        self.assertEqual(status, 410)
        self.assertEqual(data, {'verified': False, 'status': 'closed', 'detail': PERMIT_VERIFY_CLOSED_MESSAGE})
        self.assertEqual(self.http('GET', f'{VERIFY}?code=SYN-ACT-002', authenticated=False)[0], 200)

    # -- delete paths --------------------------------------------------------------------

    def test_a_renewal_can_no_longer_be_hard_deleted(self):
        before = self.snapshot()
        status, data = self.http('DELETE', f'/api/sanitation/renewals/{self.renewal.pk}/')
        self.assertEqual((status, data['code']), (409, 'renewal_deletion_protected'))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.http('DELETE', f'{BASE}{self.record.pk}/')[0], 409)  # unchanged retention

    def test_old_app_requests_still_work_for_active_establishments(self):
        status, data = self.http('POST', '/api/mobile/sanitation/inspections/', {
            'establishment': self.other.pk, 'inspection_date': self.today.isoformat(), 'is_draft': True,
            'findings': '', 'remarks': '', 'status_after_inspection': 'good_standing',
            'checklist_items': [{'requirement_name': 'Requirement A', 'is_complied': True, 'notes': ''}]})
        self.assertEqual(status, 201, data)
        self.assertEqual(self.http('PATCH', f'{BASE}{self.other.pk}/', {'latitude': 14.2, 'longitude': 121.8})[0], 200)


@skipUnless(apps.is_installed('django.contrib.admin'), 'needs django.contrib.admin (isolated --unit runner)')
class EstablishmentArchiveAdminTests(ArchiveFixture, TransactionTestCase):
    """Django admin cannot edit an archived establishment (it has no archive fields to edit either)."""

    def setUp(self):
        self.build()

    def test_admin_change_of_an_archived_record_is_refused(self):
        from django.contrib import admin as django_admin
        from django.core.exceptions import PermissionDenied
        from api.admin import SanitaryEstablishmentAdmin, SanitaryEstablishmentAdminForm

        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(is_archived=True)
        form = SanitaryEstablishmentAdminForm(instance=self.record, data={})
        self.assertFalse(form.is_valid())
        self.assertIn('archived', ' '.join(form.non_field_errors()))
        model_admin = SanitaryEstablishmentAdmin(SanitaryEstablishment, django_admin.site)
        self.record.business_name = 'Renamed in admin'
        with self.assertRaises(PermissionDenied):
            model_admin.save_model(None, self.record, None, True)
        self.assertEqual(SanitaryEstablishment.objects.get(pk=self.record.pk).business_name, 'Synthetic Archived Bakery')
        for field in ('is_archived', 'archived_at', 'archived_by', 'archive_reason'):
            self.assertIn(field, model_admin.readonly_fields)


@skipUnless(connection.vendor == 'postgresql', 'needs real row locks (owned PostgreSQL runner)')
@override_settings(USE_SEED_DATA=False, ROOT_URLCONF='api.test_establishment_archive')
class EstablishmentArchiveRacePostgresTests(ArchiveFixture, TransactionTestCase):
    """Archive racing an inspection finalize or a renewal advance: whoever commits first wins, and the
    loser either waits and is refused (409, nothing written) or waits and then succeeds."""

    def setUp(self):
        self.build()

    def client_for(self, name='office'):
        client = APIClient()
        client.force_authenticate(user=User.objects.get(pk=self.users[name].pk))
        return client

    @staticmethod
    def in_thread(work):
        try:
            return work()
        finally:
            connections.close_all()

    def wait_for_waiters(self, count):
        deadline = time.monotonic() + 15
        waiting = -1
        while time.monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_stat_clear_snapshot()")
                cursor.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                               "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'")
                waiting = cursor.fetchone()[0]
            if waiting >= count:
                break
            time.sleep(0.05)
        self.assertEqual(waiting, count)

    def finalize_body(self):
        return {'is_draft': False, 'base_inspection_id': None,
                'checklist_items': [{'id': self.draft.checklist_items.get().pk, 'requirement_name': 'Requirement A',
                                     'is_complied': True, 'notes': ''}]}

    def race(self, first, second):
        """Run `first` in an open transaction (in this thread), start `second` in another thread,
        wait until it is blocked on a lock, then commit `first`. Returns both results."""
        second_client = self.client_for()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                first_result = first(self.client_for())
                future = pool.submit(self.in_thread, lambda: second(second_client))
                self.wait_for_waiters(1)
            return first_result, future.result(timeout=30)

    def archive(self, client):
        response = client.post(f'{BASE}{self.record.pk}/archive/', {'reason': 'race'}, format='json')
        return response.status_code, response.json()

    def finalize(self, client):
        response = client.patch(f'/api/sanitation/inspections/{self.draft.pk}/', self.finalize_body(), format='json')
        return response.status_code, response.json()

    def advance(self, client):
        response = client.patch(f'/api/sanitation/renewals/{self.renewal.pk}/', {'action': 'advance_stage'}, format='json')
        return response.status_code, response.json()

    def test_archive_first_then_finalize_waits_and_is_refused(self):
        archived, finalized = self.race(self.archive, self.finalize)
        self.assertEqual(archived[0], 200)
        self.assertEqual((finalized[0], finalized[1]['code']), (409, ESTABLISHMENT_ARCHIVED_CODE))
        draft = SanitaryInspection.objects.get(pk=self.draft.pk)
        self.assertEqual((draft.is_draft, draft.finalized_at), (True, None))
        self.assertEqual(SanitaryEstablishment.objects.get(pk=self.record.pk).compliance_status, 'good_standing')

    def test_finalize_first_then_archive_waits_and_succeeds(self):
        finalized, archived = self.race(self.finalize, self.archive)
        self.assertEqual(finalized[0], 200, finalized)
        self.assertEqual(archived[0], 200, archived)
        self.assertFalse(SanitaryInspection.objects.get(pk=self.draft.pk).is_draft)
        self.assertTrue(SanitaryEstablishment.objects.get(pk=self.record.pk).is_archived)

    def test_archive_first_then_renewal_advance_waits_and_is_refused(self):
        archived, advanced = self.race(self.archive, self.advance)
        self.assertEqual(archived[0], 200)
        self.assertEqual((advanced[0], advanced[1]['code']), (409, ESTABLISHMENT_ARCHIVED_CODE))
        self.assertEqual(SanitaryPermitRenewal.objects.get(pk=self.renewal.pk).stage, 'notice_sent')

    def test_renewal_advance_first_then_archive_waits_and_succeeds(self):
        advanced, archived = self.race(self.advance, self.archive)
        self.assertEqual((advanced[0], advanced[1]['stage']), (200, 'application_filed'))
        self.assertEqual(archived[0], 200)
        self.assertEqual(SanitaryPermitRenewal.objects.get(pk=self.renewal.pk).stage, 'application_filed')
        self.assertTrue(SanitaryEstablishment.objects.get(pk=self.record.pk).is_archived)


class EstablishmentArchiveMigrationTests(TransactionTestCase):
    """0087 adds the archive columns: every row stays active, and it reverses keeping every row."""

    BEFORE = [('api', '0086_userprofile_sanitation_account_type')]
    AFTER = [('api', '0087_sanitaryestablishment_archive')]
    COLUMNS = {'is_archived', 'archived_at', 'archived_by_id', 'archive_reason'}

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

    def columns(self):
        with connection.cursor() as cursor:
            return {c.name for c in connection.introspection.get_table_description(cursor, 'api_sanitaryestablishment')}

    def test_forwards_keeps_rows_active_and_backwards_keeps_rows(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.BEFORE)
        old = executor.loader.project_state(self.BEFORE).apps
        kind = old.get_model('api', 'SanitaryBusinessType').objects.create(name='Synthetic migration type')
        Establishment = old.get_model('api', 'SanitaryEstablishment')
        made = {Establishment.objects.create(business_name=f'Mig {n}', owner_name='o', business_type=kind,
                                             barangay='Daungan', address='a').pk: f'Mig {n}' for n in range(3)}
        self.assertFalse(self.COLUMNS & self.columns())

        executor = MigrationExecutor(connection)
        executor.migrate(self.AFTER)
        new = executor.loader.project_state(self.AFTER).apps
        rows = {e.pk: (e.business_name, e.is_archived, e.archived_at, e.archived_by_id, e.archive_reason)
                for e in new.get_model('api', 'SanitaryEstablishment').objects.all()}
        self.assertEqual(rows, {pk: (name, False, None, None, '') for pk, name in made.items()})
        if connection.vendor == 'postgresql':
            # Exactly what backend/cutover_wsgi.py requires of the physical columns.
            with connection.cursor() as cursor:
                cursor.execute("SELECT column_name, udt_name, is_nullable, column_default FROM information_schema.columns "
                               "WHERE table_schema='public' AND table_name='api_sanitaryestablishment' "
                               "AND column_name IN ('is_archived','archived_at','archived_by_id','archive_reason')")
                self.assertEqual(sorted(cursor.fetchall()), [
                    ('archive_reason', 'text', 'NO', "''::text"), ('archived_at', 'timestamptz', 'YES', None),
                    ('archived_by_id', 'int4', 'YES', None), ('is_archived', 'bool', 'NO', 'false')])
        # A row inserted without the new columns (the previous backend during the deploy) gets the defaults.
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO api_sanitaryestablishment (business_name, owner_name, business_type_id, permit_size, barangay, "
                "address, contact_number, has_permit, permit_number, compliance_status, permit_status, enforcement_stage, "
                "remarks, created_at, updated_at) VALUES (%s,%s,%s,'sp','Daungan','a','',false,'','not_yet_inspected',"
                "'no_permit','','',%s,%s)", ['Old insert', 'o', kind.pk, timezone.now(), timezone.now()])
        inserted = new.get_model('api', 'SanitaryEstablishment').objects.get(business_name='Old insert')
        self.assertEqual((inserted.is_archived, inserted.archive_reason), (False, ''))
        new.get_model('api', 'SanitaryEstablishment').objects.filter(pk=inserted.pk).update(is_archived=True)

        executor = MigrationExecutor(connection)
        executor.migrate(self.BEFORE)
        self.assertFalse(self.COLUMNS & self.columns())
        back = executor.loader.project_state(self.BEFORE).apps
        self.assertEqual({e.pk: e.business_name for e in back.get_model('api', 'SanitaryEstablishment').objects.all()},
                         {**made, inserted.pk: 'Old insert'})

    def test_it_is_one_additive_migration_after_0086(self):
        import importlib

        migration = importlib.import_module('api.migrations.0087_sanitaryestablishment_archive').Migration
        self.assertIn(('api', '0086_userprofile_sanitation_account_type'), migration.dependencies)
        self.assertEqual([type(op).__name__ for op in migration.operations],
                         ['AddField', 'AddField', 'AddField', 'AddField', 'AddIndex'])
        fields = {op.name: op.field for op in migration.operations if type(op).__name__ == 'AddField'}
        self.assertEqual(set(fields), {'is_archived', 'archived_at', 'archived_by', 'archive_reason'})
        self.assertEqual((fields['is_archived'].default, fields['is_archived'].db_default), (False, False))
        self.assertEqual((fields['archive_reason'].default, fields['archive_reason'].db_default), ('', ''))
        self.assertTrue(fields['archived_at'].null and fields['archived_by'].null)
