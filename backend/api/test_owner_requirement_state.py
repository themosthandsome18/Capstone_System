"""SAN-28 B6: public allowlisted projection of the shared inspection state."""
import json
from datetime import timedelta
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.apps import apps
from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import LiveServerTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection,
    SanitaryPermitRenewal, SanitaryRequirement, UserProfile)
from api.services.sanitation import build_requirement_state
from api.services.tracking_codes import hash_tracking_code, normalize_tracking_code

KEY = 'synthetic-b6-test-hmac-only'
CODE = 'MBN-7KQ4-XP2M'
PUBLIC = '/api/mobile/sanitation/establishment-status/'
KEYS = {'business_name', 'business_type', 'barangay', 'permit_number', 'permit_status',
        'permit_status_label', 'permit_expiry_date', 'days_left', 'is_expired',
        'renewal_notice', 'expired_notice', 'suspended_notice', 'requirements', 'requirements_note',
        'inspection_result'}
NEUTRAL = 'No finalized inspection recorded yet.'
ITEM_KEYS = {'name', 'submitted', 'note'}


def without_requirement_notes(body):
    """The body with each item's `note` blanked. Owner decision (2026-11-29): requirement
    notes are public, so only there may the note sentinel appear; every other private
    value must still be absent."""
    return {**body, 'requirements': [{**item, 'note': None} for item in body.get('requirements', [])]}


class Fixture:
    def setUp(self):
        caches['throttle'].clear()
        self.today = timezone.localdate()
        self.kind = SanitaryBusinessType.objects.create(name='Synthetic B6 type')
        self.a = self.requirement('Requirement A')
        self.b = self.requirement('Requirement B')
        self.record = SanitaryEstablishment.objects.create(business_name='Synthetic B6 shop',
            owner_name='PRIVATE OWNER SENTINEL', address='PRIVATE ADDRESS SENTINEL',
            contact_number='PRIVATE CONTACT SENTINEL', remarks='PRIVATE REMARK SENTINEL',
            business_type=self.kind, permit_size='sp', barangay='Daungan', permit_status='active',
            permit_expiry_date=self.today + timedelta(days=30),
            tracking_code_hash=hash_tracking_code(normalize_tracking_code(CODE), KEY))

    def requirement(self, name, size='sp'):
        return SanitaryRequirement.objects.create(business_type=self.kind, permit_size=size, requirement_name=name)

    def inspection(self, ticks=(True, False), draft=False, day=None, names=None, **extra):
        row = SanitaryInspection.objects.create(establishment=self.record, inspector_name='PRIVATE INSPECTOR SENTINEL',
            inspection_date=day or self.today, is_draft=draft, findings='PRIVATE FINDING SENTINEL',
            remarks='PRIVATE INSPECTION SENTINEL', photo_documentation='PRIVATE PHOTO SENTINEL', **extra)
        for name, tick in zip(names or ['Requirement A', 'Requirement B'], ticks):
            row.checklist_items.create(requirement_name=name, is_complied=tick, notes='PRIVATE NOTE SENTINEL')
        return row

    def renewal(self, names):
        return SanitaryPermitRenewal.objects.create(establishment=self.record,
            renewal_id='SYNTHETIC-B6-' + str(SanitaryPermitRenewal.objects.count()),
            permit_number='SYNTHETIC', expiration_date=self.today + timedelta(days=30),
            stage='requirements_review', submitted_requirements=names)

    @staticmethod
    def snapshot():
        return {model._meta.label: list(model._base_manager.order_by('pk').values())
                for model in apps.get_models()}

    def public(self):
        response = APIClient().post(PUBLIC, {'code': CODE}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response['Cache-Control'], 'no-store')
        return response.json()

    def expected(self):
        state = build_requirement_state(self.record, include_notes=True)
        observed = state['base_inspection_id'] is not None
        return [{'name': item['name'], 'submitted': item['is_complied'] if observed and item['from_base'] else None,
                 'note': item['note'] if observed and item['from_base'] else None}
                for item in state['requirements']]


@override_settings(USE_SEED_DATA=False, TRACKING_CODE_KEY=KEY)
class OwnerRequirementStateTests(Fixture, TestCase):
    def test_all_some_none_use_inspection_not_contradictory_renewal(self):
        renewal = self.renewal([])
        for ticks in ((True, True), (True, False), (False, False)):
            with self.subTest(ticks=ticks):
                self.inspection(ticks)
                renewal.submitted_requirements = [row.requirement_name for row, tick in zip((self.a,self.b),ticks) if not tick]
                renewal.save()
                self.assertEqual(self.public()['requirements'], self.expected())
                self.assertEqual([item['submitted'] for item in self.public()['requirements']], list(ticks))

    def test_no_finalized_inspection_is_neutral_even_with_renewal_or_draft(self):
        self.renewal(['Requirement A', 'Requirement B'])
        self.inspection((True, True), draft=True)
        body = self.public()
        self.assertEqual(body['requirements'], self.expected())
        self.assertEqual(body['requirements_note'], NEUTRAL)

    def test_zero_catalogue_is_explicit_even_with_historical_evidence(self):
        self.inspection((True, True))
        self.renewal(['Retired paperwork'])
        SanitaryRequirement.objects.filter(business_type=self.kind).delete()
        body = self.public()
        self.assertEqual(body['requirements'], [])
        self.assertEqual(body['requirements_note'], 'No requirements set yet')

    def test_drafts_do_not_override_finalized_state(self):
        self.inspection((False, True))
        self.inspection((True, False), draft=True, day=self.today + timedelta(days=1))
        self.assertEqual(self.public()['requirements'], self.expected())

    def test_ordering_date_then_finalized_timestamp_then_id(self):
        stamp = timezone.now()
        low = self.inspection((True, False), finalized_at=stamp + timedelta(hours=1))
        high = self.inspection((False, True), finalized_at=stamp)
        self.inspection((True, True), day=self.today - timedelta(days=1), finalized_at=stamp + timedelta(days=1))
        self.assertEqual(self.public()['requirements'], self.expected())
        self.assertEqual(self.public()['requirements'][0]['submitted'], True)
        SanitaryInspection.objects.filter(pk=high.pk).update(finalized_at=low.finalized_at)
        self.assertEqual(self.public()['requirements'], self.expected())
        self.assertEqual(self.public()['requirements'][0]['submitted'], False)

    def test_exact_size_has_no_other_size_fallback(self):
        self.requirement('Large only', size='large')
        self.record.permit_size = 'large'; self.record.save()
        self.inspection((True,), names=['Large only'])
        self.assertEqual(self.public()['requirements'], self.expected())
        SanitaryRequirement.objects.filter(business_type=self.kind, permit_size='large').delete()
        self.assertEqual(self.public()['requirements'], [])

    def test_names_repeats_case_spacing_and_retired_items_match_shared_rules(self):
        self.requirement(' Requirement A ')
        self.requirement('requirement a')
        self.requirement('Two  spaces')
        self.inspection((True, False, True, True, True, True),
            names=[' Requirement A ', 'Requirement A', 'requirement a', 'Two spaces', 'Requirement B', 'Retired'])
        self.renewal(['Retired paperwork'])
        self.assertEqual(self.public()['requirements'], self.expected())
        self.assertEqual([r['submitted'] for r in self.public()['requirements']], [True, True, False, True, None])

    def test_public_fields_only_and_lookup_never_mutates_records(self):
        self.inspection()
        self.renewal(['Retired paperwork'])
        before = self.snapshot()
        body = self.public()
        self.assertEqual(set(body), KEYS)
        self.assertEqual(set(body['requirements'][0]), ITEM_KEYS)
        self.assertNotIn('PRIVATE', json.dumps(without_requirement_notes(body)))
        self.assertEqual(body['permit_status'], 'active')
        self.assertEqual(self.snapshot(), before)

    def test_new_finalized_state_is_visible_without_renewal(self):
        self.inspection((True, False))
        self.assertEqual(self.public()['requirements'][0]['submitted'], True)
        self.inspection((False, True))
        self.assertEqual(self.public()['requirements'], self.expected())
        self.assertEqual(self.public()['requirements'][0]['submitted'], False)


@override_settings(USE_SEED_DATA=False, TRACKING_CODE_KEY=KEY)
class OwnerRequirementHTTPTests(Fixture, LiveServerTestCase):
    host = '127.0.0.1'
    requests = 0

    @classmethod
    def tearDownClass(cls):
        try:
            print('B6 real loopback HTTP requests:', cls.requests)
        finally:
            super().tearDownClass()

    def setUp(self):
        super().setUp()
        user = User.objects.create_user('synthetic_b6_staff')
        UserProfile.objects.update_or_create(user=user, defaults={'role': 'sanitation'})
        self.token = Token.objects.create(user=user).key

    def request(self, path=PUBLIC, body=None, method='POST', authenticated=False):
        headers = {'Content-Type': 'application/json'}
        if authenticated:
            headers['Authorization'] = 'Token ' + self.token
        request = Request(self.live_server_url + path, method=method, headers=headers,
            data=None if body is None else json.dumps(body).encode())
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            result = json.loads(response.read())
            type(self).requests += 1
            if path == PUBLIC:
                self.assertEqual(response.headers.get('Cache-Control'), 'no-store')
                if response.status == 429:
                    self.assertGreater(int(response.headers['Retry-After']), 0)
            return response.status, result

    def lookup(self):
        before = self.snapshot()
        code, body = self.request(body={'code': CODE})
        self.assertEqual(code, 200, body)
        self.assertEqual(set(body), KEYS)
        self.assertNotIn('PRIVATE', json.dumps(without_requirement_notes(body)))
        self.assertTrue(all(set(item) == ITEM_KEYS for item in body['requirements']))
        self.assertEqual(self.snapshot(), before)
        return body

    def assert_shared(self):
        code, shared = self.request(f'/api/sanitation/establishments/{self.record.pk}/requirement-state/',
                                    method='GET', authenticated=True)
        self.assertEqual(code, 200)
        expected = [{'name': row['name'], 'submitted': row['is_complied']
                     if shared['base_inspection_id'] is not None else None} for row in shared['requirements']]
        # The staff endpoint carries no notes; compare the shared state, then the notes separately.
        public = self.lookup()['requirements']
        self.assertEqual([{'name': item['name'], 'submitted': item['submitted']} for item in public], expected)
        state = build_requirement_state(self.record, include_notes=True)
        observed = state['base_inspection_id'] is not None
        self.assertEqual([item['note'] for item in public],
                         [row['note'] if observed and row['from_base'] else None for row in state['requirements']])

    def test_neutral_draft_and_renewal_then_actual_finalization_and_reload(self):
        permit_before = {k: v for k, v in SanitaryEstablishment.objects.values().get(pk=self.record.pk).items()
                         if 'permit' in k or 'enforcement' in k}
        self.renewal(['Requirement A', 'Requirement B', 'Retired paperwork'])
        self.assertEqual(self.lookup()['requirements_note'], NEUTRAL)
        self.assert_shared()
        body = {'establishment': self.record.pk, 'inspection_date': self.today.isoformat(),
            'is_draft': True, 'checklist_items': [
                {'requirement_name': 'Requirement A', 'is_complied': True, 'notes': ' Exact historical note '},
                {'requirement_name': 'Requirement B', 'is_complied': False}]}
        code, draft = self.request('/api/sanitation/inspections/', body, authenticated=True)
        self.assertEqual(code, 201, draft)
        self.assertEqual(self.lookup()['requirements_note'], NEUTRAL)
        self.assert_shared()
        child_before = list(SanitaryInspection.objects.get(pk=draft['id']).checklist_items.order_by('pk').values())
        code, final = self.request(f"/api/sanitation/inspections/{draft['id']}/", {'is_draft': False},
                                   method='PATCH', authenticated=True)
        self.assertEqual(code, 200, final)
        self.assertEqual(final['status_after_inspection'], 'for_completion')
        self.assertEqual(list(SanitaryInspection.objects.get(pk=draft['id']).checklist_items.order_by('pk').values()),child_before)

        permit_after = {k: v for k, v in SanitaryEstablishment.objects.values().get(pk=self.record.pk).items()
                        if 'permit' in k or 'enforcement' in k}
        self.assertEqual(permit_after, permit_before)
        self.assert_shared()
        self.assertEqual([r['submitted'] for r in self.lookup()['requirements']], [True, False])
        historical = list(SanitaryInspection.objects.filter(pk=draft['id']).values())
        body['is_draft'] = False
        body['base_inspection_id'] = draft['id']
        for item in body['checklist_items']: item['is_complied'] = True
        code, newest = self.request('/api/sanitation/inspections/', body, authenticated=True)
        self.assertEqual(code, 201, newest)
        self.assertEqual(newest['status_after_inspection'], 'good_standing')
        self.assert_shared()
        self.assertEqual([r['submitted'] for r in self.lookup()['requirements']], [True, True])
        self.assertEqual(list(SanitaryInspection.objects.filter(pk=draft['id']).values()), historical)
        self.assertEqual(list(SanitaryInspection.objects.get(pk=draft['id']).checklist_items.order_by('pk').values()),child_before)

    def test_permit_expiry_suspension_zero_catalogue_and_read_only(self):
        self.inspection((False, False))
        self.assert_shared()
        for state, day, display in (('active', self.today + timedelta(days=30), 'active'),
                                  ('suspended', self.today + timedelta(days=30), 'suspended'),
                                  ('active', self.today - timedelta(days=1), 'expired')):
            SanitaryEstablishment.objects.filter(pk=self.record.pk).update(permit_status=state, permit_expiry_date=day)
            body = self.lookup()
            self.assertEqual(body['permit_status'], display)
            self.assertEqual(body['days_left'], (day-self.today).days)
            self.assertEqual(bool(body['renewal_notice']), day >= self.today)
            self.assertEqual(bool(body['expired_notice']), day < self.today)
            self.assertEqual(bool(body['suspended_notice']), state == 'suspended')
        SanitaryRequirement.objects.filter(business_type=self.kind).delete()
        self.assertEqual(self.lookup()['requirements'], [])
        self.assertEqual(self.lookup()['requirements_note'], 'No requirements set yet')
        self.assert_shared()

    def test_code_scope_cannot_be_redirected_and_missing_configuration_stays_503(self):
        other_kind = SanitaryBusinessType.objects.create(name='Synthetic other public type')
        SanitaryRequirement.objects.create(business_type=other_kind, permit_size='sp', requirement_name='Other type only')
        other_code = 'MBN-9KQ4-XP2M'
        other = SanitaryEstablishment.objects.create(business_name='Synthetic other public shop',
            owner_name='PRIVATE OTHER OWNER', address='PRIVATE OTHER ADDRESS', barangay='Daungan',
            business_type=other_kind, permit_size='sp',
            tracking_code_hash=hash_tracking_code(normalize_tracking_code(other_code), KEY))
        before = self.snapshot()
        code, body = self.request(body={'code': CODE, 'establishment_id': other.pk})
        self.assertEqual(code, 200)
        self.assertEqual(body['business_name'], self.record.business_name)
        self.assertNotIn('Other type only', json.dumps(body))
        code, body = self.request(body={'code': other_code})
        self.assertEqual(code, 200)
        self.assertEqual(body['requirements'], [{'name': 'Other type only', 'submitted': None, 'note': None}])
        self.assertNotIn('Requirement A', json.dumps(body))
        with override_settings(TRACKING_CODE_KEY='', DEBUG=False):
            self.assertEqual(self.request(body={'code': CODE})[0], 503)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_replaced_unauthorized_identifiers_and_throttling(self):
        before = self.snapshot()
        wrong = [{'code': ''}, {'code': 'invalid'}, {'code': 'MBN-2222-2222'},
                 {'code': str(self.record.pk)}, {'establishment_id': self.record.pk}]
        responses = [self.request(body=body) for body in wrong]
        self.assertTrue(all(status == 404 for status, _ in responses))
        self.assertTrue(all(body == responses[0][1] for _, body in responses))
        self.assertEqual(self.request(f'/api/sanitation/establishments/{self.record.pk}/requirement-state/', method='GET')[0],401)
        self.assertEqual(self.request(body={'code': CODE})[0], 200)
        self.assertEqual(self.snapshot(), before)
        # Simulate a legitimately replaced code without invoking encryption/QR changes.
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
            tracking_code_hash=hash_tracking_code(normalize_tracking_code('MBN-8KQ4-XP2M'), KEY))
        self.assertEqual(self.request(body={'code': CODE})[0],404)
        for _ in range(14): self.assertEqual(self.request(body={'code':'invalid'})[0],404)
        self.assertEqual(self.request(body={'code':'invalid'})[0],429)
