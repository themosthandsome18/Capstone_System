"""Staff notifications N1 (owner-approved plan, option A in-app; no migration).

Events notify "Sanitation management" (admin, Sanitation head, Office), never the actor and never an
inactive account; staff-account events notify admin + head only. Field and unclassified accounts get
nothing new, Tourism is unchanged. Messages carry IDs, category, barangay, priority, business name or
an account label, never a reporter's name/contact/description/photos or a household head's name.
Household creations are grouped: one unread notice per recipient per barangay per day, updated in place.
A notice that cannot be made never fails the save. Synthetic data only.
"""
import json
import time
from io import StringIO
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import skipUnless
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.contrib.auth.models import Group, User
from django.core.cache import caches
from django.core.management import call_command
from django.db import connection, connections, transaction
from django.db.models import Count
from django.test import LiveServerTestCase, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import include, path
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (
    Barangay, HouseholdSanitationRecord, Notification, SanitaryBusinessType, SanitaryComplaint,
    SanitaryEstablishment, SanitaryInspection, SanitaryPermitRenewal, SanitaryRequirement, UserProfile,
)
from api.services.staff_accounts import HEAD_GROUP_NAME

# The owned-PostgreSQL runner serves a restricted URLconf; every class here uses the real API routes.
urlpatterns = [path('api/', include('api.urls'))]

PASSWORD = 'Synthetic-Notice-Pass-91'
MANAGEMENT = {'admin', 'admin2', 'superuser', 'head', 'office'}
FIELD_TYPES = ('barangay_sanidad', 'establishment_inspector', 'household_surveyor')
REPORTER = {'complainant_name': 'Rosa Reporter-Secret', 'contact_number': '09170000123',
            'description': 'Private description text that names Neighbour Secretname'}


class Fixture:
    def build(self):
        caches['throttle'].clear()
        self.today = timezone.localdate()
        Barangay.objects.get_or_create(name='Daungan')
        Barangay.objects.get_or_create(name='Lual')
        self.users = {}
        rows = [('admin', 'admin', ''), ('admin2', 'admin', ''), ('head', 'sanitation', 'office'),
                ('office', 'sanitation', 'office'), ('unclassified', 'sanitation', ''),
                ('tourism', 'tourism', ''), ('inactive', 'sanitation', 'office')]
        rows += [(kind, 'sanitation', kind) for kind in FIELD_TYPES]
        for name, role, kind in rows:
            user = User.objects.create_user(f'syn_ntf_{name}', password=PASSWORD,
                                            first_name=name.title(), last_name='Synthetic')
            UserProfile.objects.update_or_create(user=user, defaults={'role': role, 'sanitation_account_type': kind})
            self.users[name] = user
        superuser = User.objects.create_superuser('syn_ntf_superuser', password=PASSWORD)
        self.users['superuser'] = superuser
        self.users['inactive'].is_active = False
        self.users['inactive'].save()
        self.users['head'].groups.add(Group.objects.get_or_create(name=HEAD_GROUP_NAME)[0])
        self.kind = SanitaryBusinessType.objects.create(name='Synthetic notice type', inspection_frequency='Annual')
        SanitaryRequirement.objects.create(business_type=self.kind, permit_size='sp', requirement_name='Requirement A')
        self.record = SanitaryEstablishment.objects.create(
            business_name='Synthetic Notice Bakery', owner_name='Owner Secretperson', business_type=self.kind,
            permit_size='sp', barangay='Daungan', address='Synthetic St', permit_number='SYN-NTF-001',
            permit_status='active', has_permit=True, permit_issued_date=self.today - timedelta(days=300),
            permit_expiry_date=self.today + timedelta(days=200), compliance_status='good_standing')

    def username(self, name):
        return self.users[name].username

    def names(self, queryset):
        by_pk = {user.pk: name for name, user in self.users.items()}
        return sorted(by_pk[pk] for pk in queryset.values_list('recipient_user_id', flat=True))

    def notices(self, related_model, **extra):
        return Notification.objects.filter(module='sanitation', related_model=related_model, **extra)

    def assert_management_except(self, queryset, *actors, plus=()):
        self.assertEqual(self.names(queryset), sorted((MANAGEMENT | set(plus)) - set(actors)))

    def assert_private(self, queryset, *secrets):
        for notice in queryset:
            text = f'{notice.title} {notice.message}'
            for secret in secrets:
                self.assertNotIn(secret, text)


@override_settings(USE_SEED_DATA=False, ROOT_URLCONF='api.test_staff_notifications')
class StaffNotificationTests(Fixture, TestCase):
    def setUp(self):
        self.build()

    def client_for(self, name=None):
        client = APIClient()
        if name:
            client.force_authenticate(user=User.objects.get(pk=self.users[name].pk))
        return client

    def report(self, client=None, **extra):
        body = {'category': 'Contaminated Water Source', 'barangay': 'Daungan',
                'location_address': 'Synthetic corner', **REPORTER, **extra}
        return (client or self.client_for()).post('/api/mobile/sanitation/reports/', body, format='json')

    def household(self, name='household_surveyor', barangay='Daungan', web=False, **extra):
        body = {'household_head': 'Head Secretname', 'barangay': barangay, 'toilet_type': 'water_sealed',
                'water_level': 'level_3', 'waste_disposal': 'collected', **extra}
        url = '/api/households/records/' if web else '/api/mobile/sanitation/household-surveys/'
        return self.client_for(name).post(url, body, format='json')

    def finalize_body(self, ticked=True, draft=False):
        return {'establishment': self.record.pk, 'inspection_date': self.today.isoformat(), 'is_draft': draft,
                'findings': 'Findings Secretphrase', 'remarks': 'Remarks Secretphrase',
                'checklist_items': [{'requirement_name': 'Requirement A', 'is_complied': ticked}]}

    # --- community reports -------------------------------------------------------------------------

    def test_public_report_notifies_management_privately_and_replay_does_not_notify_again(self):
        response = self.report(client_submission_id='syn-ntf-replay-1')
        self.assertEqual(response.status_code, 201, response.content)
        complaint = SanitaryComplaint.objects.get()
        notices = self.notices('SanitaryComplaint', related_object_id=str(complaint.pk))
        self.assert_management_except(notices, plus=FIELD_TYPES)  # field accounts too (owner decision)
        notice = notices.first()
        self.assertEqual((notice.notification_type, notice.title), ('system', 'New community report'))
        for part in (complaint.complaint_id, 'Contaminated Water Source', 'Daungan', 'High'):
            self.assertIn(part, notice.message)
        self.assert_private(notices, *REPORTER.values(), 'Synthetic corner')
        replay = self.report(client_submission_id='syn-ntf-replay-1')
        self.assertEqual(replay.status_code, 200, replay.content)
        self.assertEqual(SanitaryComplaint.objects.count(), 1)
        self.assertEqual(self.notices('SanitaryComplaint').count(), len(MANAGEMENT) + len(FIELD_TYPES))

    def test_staff_web_report_does_not_notify_its_author(self):
        response = self.client_for('office').post('/api/sanitation/complaints/', {
            'category': 'Other Sanitation Concern', 'barangay': 'Daungan', 'description': REPORTER['description'],
            'complainant_name': REPORTER['complainant_name'], 'contact_number': REPORTER['contact_number'],
            'reported_date': self.today.isoformat(), 'priority': 'medium', 'status': 'pending'}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        notices = self.notices('SanitaryComplaint')
        self.assert_management_except(notices, 'office', plus=FIELD_TYPES)
        self.assert_private(notices, *REPORTER.values())

    def test_complaint_status_change_is_off(self):
        self.report()
        before = Notification.objects.count()
        complaint = SanitaryComplaint.objects.get()
        response = self.client_for('office').patch(f'/api/sanitation/complaints/{complaint.pk}/',
                                                   {'status': 'resolved'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Notification.objects.count(), before)

    # --- households ---------------------------------------------------------------------------------

    def digest(self, barangay='Daungan'):
        return self.notices('HouseholdSurveyDay', related_object_id=barangay, related_due_date=self.today)

    def test_households_are_grouped_per_recipient_barangay_and_day(self):
        self.assertEqual(self.household().status_code, 201)
        notices = self.digest()
        self.assert_management_except(notices)
        self.assertEqual({n.message for n in notices}, {'1 household surveyed in Daungan today.'})
        self.assertEqual(self.household().status_code, 201)
        notices = self.digest()
        self.assert_management_except(notices)
        self.assertEqual({n.message for n in notices}, {'2 households surveyed in Daungan today.'})
        self.assert_private(notices, 'Head Secretname')
        self.assertEqual(self.household(barangay='Lual').status_code, 201)
        self.assertEqual({n.message for n in self.digest('Lual')}, {'1 household surveyed in Lual today.'})
        self.assertEqual(self.digest().count(), len(MANAGEMENT))
        # Once read, the next household starts a new unread notice (the read one stays as it was).
        self.digest().filter(recipient_user=self.users['admin']).update(is_read=True)
        self.assertEqual(self.household().status_code, 201)
        admin_rows = self.digest().filter(recipient_user=self.users['admin']).order_by('id')
        self.assertEqual([(n.is_read, n.message) for n in admin_rows],
                         [(True, '2 households surveyed in Daungan today.'),
                          (False, '3 households surveyed in Daungan today.')])
        self.assertEqual(self.digest().filter(recipient_user=self.users['head']).count(), 1)

    def test_mobile_upsert_of_an_existing_household_is_not_a_new_household(self):
        self.assertEqual(self.household(household_code='SYN-NTF-HH-1').status_code, 201)
        before = list(self.digest().values_list('id', 'message'))
        self.assertEqual(self.household(household_code='SYN-NTF-HH-1', remarks='x').status_code, 201)
        self.assertEqual(list(self.digest().values_list('id', 'message')), before)

    def test_web_household_does_not_notify_its_author(self):
        self.assertEqual(self.household('office', web=True).status_code, 201)
        self.assert_management_except(self.digest(), 'office')

    def test_household_edit_is_off(self):
        self.household()
        record = HouseholdSanitationRecord.objects.get()
        before = Notification.objects.count()
        response = self.client_for('office').patch(f'/api/households/records/{record.pk}/',
                                                   {'address': 'Edited'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Notification.objects.count(), before)

    # --- establishments -----------------------------------------------------------------------------

    def test_recipient_matrix_for_a_new_establishment(self):
        response = self.client_for('admin').post('/api/sanitation/establishments/', {
            'business_name': 'Synthetic New Cafe', 'owner_name': 'Owner Secretperson',
            'business_type': self.kind.pk, 'address': 'Synthetic', 'barangay': 'Daungan'}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        notices = self.notices('SanitaryEstablishment', related_object_id=str(response.json()['id']))
        # admin2, superuser, head, office and the Establishment Inspector (owner decision); never the actor,
        # the other field types, unclassified, tourism or inactive.
        self.assert_management_except(notices, 'admin', plus=('establishment_inspector',))
        notice = notices.first()
        self.assertEqual((notice.notification_type, notice.title), ('system', 'New establishment'))
        self.assertIn('Synthetic New Cafe', notice.message)
        self.assertIn('Daungan', notice.message)
        self.assert_private(notices, 'Owner Secretperson')

    def test_establishment_edit_is_off(self):
        response = self.client_for('office').patch(f'/api/sanitation/establishments/{self.record.pk}/',
                                                   {'address': 'Edited St'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Notification.objects.count(), 0)

    def test_archive_and_restore_notify_without_the_reason(self):
        client = self.client_for('head')
        response = client.post(f'/api/sanitation/establishments/{self.record.pk}/archive/',
                               {'reason': 'Reason Secretphrase'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        archived = self.notices('SanitaryEstablishment', title='Establishment archived')
        self.assert_management_except(archived, 'head')
        self.assert_private(archived, 'Reason Secretphrase')
        # Idempotent: archiving again changes nothing and tells nobody.
        client.post(f'/api/sanitation/establishments/{self.record.pk}/archive/', {}, format='json')
        self.assertEqual(archived.count(), len(MANAGEMENT) - 1)
        response = client.post(f'/api/sanitation/establishments/{self.record.pk}/unarchive/', {}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assert_management_except(self.notices('SanitaryEstablishment', title='Establishment restored'), 'head')

    def test_enforcement_stage_notifies(self):
        response = self.client_for('office').post(
            f'/api/sanitation/establishments/{self.record.pk}/enforcement-stage/',
            {'stage': 'warning', 'expected_previous_stage': ''}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        notices = self.notices('SanitaryEnforcementStage', related_object_id=str(self.record.pk))
        self.assert_management_except(notices, 'office')
        self.assertIn('Warning', notices.first().message)

    # --- inspections --------------------------------------------------------------------------------

    def test_finalized_inspection_notifies_and_drafts_do_not(self):
        client = self.client_for('office')
        draft = client.post('/api/sanitation/inspections/', self.finalize_body(draft=True), format='json')
        self.assertEqual(draft.status_code, 201, draft.content)
        self.assertEqual(self.notices('SanitaryInspection').count(), 0)
        body = draft.json()
        response = client.patch(f'/api/sanitation/inspections/{body["id"]}/', {
            'is_draft': False, 'checklist_items': [{'id': body['checklist_items'][0]['id'],
                                                    'requirement_name': 'Requirement A', 'is_complied': True}]},
            format='json')
        self.assertEqual(response.status_code, 200, response.content)
        notices = self.notices('SanitaryInspection', related_object_id=str(body['id']))
        self.assert_management_except(notices, 'office')
        self.assertEqual((notices.first().title, notices.first().severity), ('Inspection finalized', 'info'))
        self.assertIn('Good Standing', notices.first().message)
        self.assert_private(notices, 'Findings Secretphrase', 'Remarks Secretphrase')

    def test_mobile_finalized_inspection_notifies_management(self):
        response = self.client_for('establishment_inspector').post('/api/mobile/sanitation/inspections/', {
            'establishment': self.record.pk, 'inspection_date': self.today.isoformat(),
            'checklist_items[0]requirement_name': 'Requirement A', 'checklist_items[0]is_complied': 'true',
        }, format='multipart')
        self.assertEqual(response.status_code, 201, response.content)
        self.assert_management_except(self.notices('SanitaryInspection'))

    def test_violation_notice_goes_to_management_without_the_actor_or_findings(self):
        response = self.client_for('office').post('/api/sanitation/inspections/', self.finalize_body(ticked=False),
                                                  format='json')
        self.assertEqual(response.status_code, 201, response.content)
        alerts = Notification.objects.filter(notification_type='violation_alert')
        self.assert_management_except(alerts, 'office')
        self.assertEqual(alerts.first().severity, 'critical')
        self.assertIn('Synthetic Notice Bakery', alerts.first().title)
        self.assert_private(alerts, 'Findings Secretphrase', 'Remarks Secretphrase')
        self.assertEqual(SanitaryInspection.objects.get().findings, 'Findings Secretphrase')

    # --- renewals -----------------------------------------------------------------------------------

    def test_only_a_permit_release_notifies(self):
        renewal = SanitaryPermitRenewal.objects.create(
            renewal_id='SYN-NTF-RNW', establishment=self.record, permit_number='SYN-NTF-001',
            expiration_date=self.today + timedelta(days=10), stage='approved')
        client = self.client_for('office')
        response = client.patch(f'/api/sanitation/renewals/{renewal.pk}/', {'remarks': 'edited'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Notification.objects.count(), 0)
        response = client.patch(f'/api/sanitation/renewals/{renewal.pk}/', {'action': 'mark_released'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        notices = self.notices('SanitaryPermitRenewal', related_object_id=str(renewal.pk))
        self.assert_management_except(notices, 'office')
        self.assertEqual(notices.first().title, 'Permit released')
        self.assertIn('Synthetic Notice Bakery', notices.first().message)
        # Releasing again (already released) is not a new release.
        client.patch(f'/api/sanitation/renewals/{renewal.pk}/', {'action': 'mark_released'}, format='json')
        self.assertEqual(notices.count(), len(MANAGEMENT) - 1)

    # --- staff accounts -----------------------------------------------------------------------------

    def staff_notices(self, title):
        return self.notices('StaffAccount', title=title)

    def assert_account_admins_except(self, queryset, *actors):
        self.assertEqual(self.names(queryset), sorted({'admin', 'admin2', 'superuser', 'head'} - set(actors)))

    def test_staff_account_events_go_to_admin_and_head_only(self):
        admin = self.client_for('admin')
        response = admin.post('/api/sanitation/staff/', {
            'username': 'syn_ntf_new', 'first_name': 'New', 'last_name': 'Person', 'password': PASSWORD,
            'sanitation_account_type': 'household_surveyor'}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        new_id = response.json()['id']
        created = self.staff_notices('Staff account created')
        self.assert_account_admins_except(created, 'admin')
        self.assertIn('New Person (syn_ntf_new)', created.first().message)

        head = self.client_for('head')
        response = head.patch(f'/api/sanitation/staff/{new_id}/', {'sanitation_account_type': 'barangay_sanidad'},
                              format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assert_account_admins_except(self.staff_notices('Staff account type changed'), 'head')

        response = admin.patch(f'/api/sanitation/staff/{self.users["office"].pk}/', {'is_sanitation_head': True},
                               format='json')
        self.assertEqual(response.status_code, 200, response.content)
        # The new head is not the actor, so they are told too.
        self.assertEqual(self.names(self.staff_notices('Sanitation head changed')),
                         sorted({'admin2', 'superuser', 'head', 'office'}))

        response = head.patch(f'/api/sanitation/staff/{new_id}/', {'first_name': 'Edited'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        before = Notification.objects.count()
        response = head.patch(f'/api/sanitation/staff/{new_id}/', {'is_active': False}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        # Office is a head now; the acting head is not told; a first-name edit told nobody.
        self.assertEqual(self.names(self.staff_notices('Staff account deactivated')),
                         sorted({'admin', 'admin2', 'superuser', 'office'}))
        self.assertEqual(Notification.objects.count(), before + 4)

        response = head.post(f'/api/sanitation/staff/{self.users["household_surveyor"].pk}/set-password/', {
            'new_password': 'Another-Synthetic-91', 'confirm_password': 'Another-Synthetic-91',
            'current_password': PASSWORD}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        reset = self.staff_notices('Staff password reset')
        self.assertEqual(self.names(reset), sorted({'admin', 'admin2', 'superuser', 'office'}))
        self.assert_private(reset, 'Another-Synthetic-91', PASSWORD)
        for name in ('unclassified', 'tourism', 'inactive', *FIELD_TYPES):
            self.assertFalse(Notification.objects.filter(recipient_user=self.users[name]).exists(), name)

    # --- a failed notice ----------------------------------------------------------------------------

    def test_a_failed_notice_never_fails_the_save(self):
        with patch('api.services.notifications.Notification.objects.bulk_create', side_effect=RuntimeError('boom')):
            response = self.client_for('office').post('/api/sanitation/establishments/', {
                'business_name': 'Synthetic Saved Anyway', 'owner_name': 'Owner', 'business_type': self.kind.pk,
                'address': 'Synthetic', 'barangay': 'Daungan'}, format='json')
            report = self.report()
            household = self.household()
        self.assertEqual((response.status_code, report.status_code, household.status_code), (201, 201, 201))
        self.assertTrue(SanitaryEstablishment.objects.filter(business_name='Synthetic Saved Anyway').exists())
        self.assertEqual(SanitaryComplaint.objects.count(), 1)
        self.assertEqual(HouseholdSanitationRecord.objects.count(), 1)
        self.assertEqual(Notification.objects.count(), 0)

    # --- reading ------------------------------------------------------------------------------------

    def test_module_filter_permissions_and_a_cheap_unread_count(self):
        self.report()
        self.household()
        office = self.client_for('office')
        with CaptureQueriesContext(connection) as queries:
            response = office.get('/api/notifications/?module=sanitation&limit=1')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual((body['unread_count'], body['module_unread_count'], len(body['results'])), (2, 2, 1))
        self.assertLessEqual(len(queries), 4)
        self.assertEqual(office.get('/api/notifications/?module=tourism').status_code, 403)
        # A field account sees only its own row: the community report (owner decision), not the household digest.
        field = self.client_for('household_surveyor').get('/api/notifications/?module=sanitation').json()
        self.assertEqual((field['unread_count'], [item['title'] for item in field['results']]), (1, ['New community report']))
        self.assertEqual(self.client_for().get('/api/notifications/?module=sanitation').status_code, 401)
        # Each person marks only their own.
        self.assertEqual(office.post('/api/notifications/mark-all-read/?module=sanitation').json()['count'], 2)
        self.assertEqual(Notification.objects.filter(is_read=False, recipient_user=self.users['head']).count(), 2)


@override_settings(USE_SEED_DATA=False, ROOT_URLCONF='api.test_staff_notifications')
class DueScanTests(Fixture, TestCase):
    def setUp(self):
        self.build()

    def inspection(self, establishment, days_ago, next_due):
        return SanitaryInspection.objects.create(
            establishment=establishment, inspector_name='Synthetic', is_draft=False,
            inspection_date=self.today - timedelta(days=days_ago), status_after_inspection='good_standing',
            next_due_date=next_due, finalized_at=timezone.now() - timedelta(days=days_ago))

    def due(self, establishment):
        return Notification.objects.filter(notification_type='inspection_due', related_object_id=str(establishment.pk))

    def test_a_superseded_inspection_creates_no_due_notice(self):
        self.inspection(self.record, 400, self.today - timedelta(days=30))  # old, overdue, superseded
        self.inspection(self.record, 5, self.today + timedelta(days=360))   # current, not due
        call_command('evaluate_due_notifications', stdout=StringIO())
        self.assertFalse(self.due(self.record).exists())

    def test_the_current_inspection_still_creates_its_due_notice(self):
        self.inspection(self.record, 400, self.today + timedelta(days=500))
        self.inspection(self.record, 5, self.today + timedelta(days=3))
        call_command('evaluate_due_notifications', stdout=StringIO())
        self.assertEqual(set(self.due(self.record).values_list('related_due_date', flat=True)),
                         {self.today + timedelta(days=3)})

    def test_a_draft_never_creates_a_due_notice(self):
        SanitaryInspection.objects.create(establishment=self.record, inspector_name='Synthetic', is_draft=True,
                                          inspection_date=self.today, next_due_date=self.today)
        call_command('evaluate_due_notifications', stdout=StringIO())
        self.assertFalse(self.due(self.record).exists())

    def test_archived_establishments_create_no_due_notices(self):
        self.inspection(self.record, 5, self.today + timedelta(days=3))
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
            is_archived=True, permit_expiry_date=self.today + timedelta(days=3))
        call_command('evaluate_due_notifications', stdout=StringIO())
        self.assertFalse(Notification.objects.filter(related_object_id=str(self.record.pk)).exists())


@override_settings(USE_SEED_DATA=False, ROOT_URLCONF='api.test_staff_notifications')
class RetentionTests(Fixture, TestCase):
    def setUp(self):
        self.build()
        self.now = timezone.now()

    def make(self, days, read, recipient='office', public=False):
        notice = Notification.objects.create(
            title='t', message='m', notification_type='public_advisory' if public else 'system',
            module='sanitation', audience_type='public' if public else 'user',
            recipient_user=None if public else self.users[recipient], is_read=read)
        Notification.objects.filter(pk=notice.pk).update(created_at=self.now - timedelta(days=days))
        return notice.pk

    def test_read_after_90_days_and_everything_after_180_days(self):
        from api.services.notifications import purge_old_notifications
        keep = [self.make(10, True), self.make(100, False), self.make(179, False), self.make(400, False, public=True)]
        gone = [self.make(91, True), self.make(181, False), self.make(200, True)]
        self.assertEqual(purge_old_notifications(now=self.now), len(gone))
        self.assertEqual(sorted(Notification.objects.values_list('pk', flat=True)), sorted(keep))

    def test_retention_is_bounded(self):
        from api.services.notifications import purge_old_notifications
        for _ in range(5):
            self.make(200, False)
        self.assertEqual(purge_old_notifications(now=self.now, batch_size=2, max_batches=1), 2)
        self.assertEqual(Notification.objects.count(), 3)
        self.assertEqual(purge_old_notifications(now=self.now, batch_size=2, max_batches=5), 3)

    @patch('api.views.notifications.config')
    def test_the_daily_cron_webhook_runs_the_retention(self, mock_config):
        mock_config.side_effect = lambda key, default='': 'syn-cron-key' if key == 'CRON_SECRET_KEY' else default
        old = self.make(200, False)
        response = APIClient().post('/api/notifications/evaluate-due/', HTTP_X_CRON_KEY='syn-cron-key')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Notification.objects.filter(pk=old).exists())
        self.assertEqual(response.json()['deleted_notifications'], 1)


@override_settings(USE_SEED_DATA=False, ROOT_URLCONF='api.test_staff_notifications')
class StaffNotificationHTTPTests(Fixture, LiveServerTestCase):
    """Real loopback HTTP from each source: web (staff token), mobile (staff token), public (no account)."""
    host = '127.0.0.1'

    def setUp(self):
        self.build()
        self.tokens = {name: Token.objects.create(user=user).key for name, user in self.users.items()}

    def http(self, method, path, body=None, user=None):
        headers = {'Content-Type': 'application/json'}
        if user:
            headers['Authorization'] = 'Token ' + self.tokens[user]
        request = Request(self.live_server_url + path, method=method, headers=headers,
                          data=None if body is None else json.dumps(body).encode())
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)

    def test_web_mobile_and_public_sources(self):
        status_code, body = self.http('POST', '/api/sanitation/establishments/', {
            'business_name': 'Synthetic HTTP Cafe', 'owner_name': 'Owner', 'business_type': self.kind.pk,
            'address': 'Synthetic', 'barangay': 'Daungan'}, user='office')
        self.assertEqual(status_code, 201, body)
        self.assert_management_except(self.notices('SanitaryEstablishment', related_object_id=str(body['id'])),
                                      'office', plus=('establishment_inspector',))

        household = {'household_head': 'Head Secretname', 'barangay': 'Daungan', 'toilet_type': 'water_sealed',
                     'water_level': 'level_3', 'waste_disposal': 'collected'}
        for _ in range(2):
            status_code, body = self.http('POST', '/api/mobile/sanitation/household-surveys/', household,
                                          user='household_surveyor')
            self.assertEqual(status_code, 201, body)
        digest = self.notices('HouseholdSurveyDay', related_object_id='Daungan')
        self.assert_management_except(digest)
        self.assertEqual({n.message for n in digest}, {'2 households surveyed in Daungan today.'})

        report = {'category': 'Severe Sewage Overflow', 'barangay': 'Daungan', 'location_address': 'Synthetic',
                  'client_submission_id': 'syn-ntf-http-1', **REPORTER}
        self.assertEqual(self.http('POST', '/api/mobile/sanitation/reports/', report)[0], 201)
        self.assertEqual(self.http('POST', '/api/mobile/sanitation/reports/', report)[0], 200)
        reports = self.notices('SanitaryComplaint')
        self.assert_management_except(reports, plus=FIELD_TYPES)
        self.assert_private(reports, *REPORTER.values())

        status_code, body = self.http('GET', '/api/notifications/?module=sanitation&limit=1', user='head')
        self.assertEqual((status_code, body['module_unread_count'], len(body['results'])), (200, 3, 1))
        # The Establishment Inspector has its own two (the new establishment and the community report; owner
        # decision), never the household digest.
        status_code, body = self.http('GET', '/api/notifications/?module=sanitation', user='establishment_inspector')
        self.assertEqual(sorted(item['title'] for item in body['results']), ['New community report', 'New establishment'])


@skipUnless(connection.vendor == 'postgresql', 'needs real locks (owned PostgreSQL runner)')
@override_settings(USE_SEED_DATA=False, ROOT_URLCONF='api.test_staff_notifications')
class HouseholdDigestRacePostgresTests(Fixture, TransactionTestCase):
    """Two households for the same barangay and day at the same time: one notice per recipient, count 2."""

    def setUp(self):
        self.build()

    def client_for(self, name):
        client = APIClient()
        client.force_authenticate(user=User.objects.get(pk=self.users[name].pk))
        return client

    def submit(self, client, code):
        response = client.post('/api/mobile/sanitation/household-surveys/', {
            'household_code': code, 'household_head': 'Race Head', 'barangay': 'Daungan', 'toilet_type': 'water_sealed',
            'water_level': 'level_3', 'waste_disposal': 'collected'}, format='json')
        return response.status_code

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

    def test_two_concurrent_households_make_one_notice_with_count_two(self):
        second = self.client_for('barangay_sanidad')
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                self.assertEqual(self.submit(self.client_for('household_surveyor'), 'SYN-RACE-1'), 201)
                future = pool.submit(self.in_thread, lambda: self.submit(second, 'SYN-RACE-2'))
                self.wait_for_waiters(1)
            self.assertEqual(future.result(timeout=30), 201)
        digest = Notification.objects.filter(related_model='HouseholdSurveyDay', related_object_id='Daungan')
        per_recipient = digest.values('recipient_user_id').annotate(rows=Count('id'))
        self.assertEqual({row['rows'] for row in per_recipient}, {1})
        self.assert_management_except(digest)
        self.assertEqual({n.message for n in digest}, {'2 households surveyed in Daungan today.'})
        self.assertEqual(HouseholdSanitationRecord.objects.count(), 2)
