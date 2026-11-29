"""Establishment Portal: unobserved requirements stay neutral; the current inspection result.

Real loopback HTTP to the public endpoint. Inspections are recorded through the staff API,
so the result is the server-computed one.
"""
import json
from datetime import timedelta
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import LiveServerTestCase, override_settings
from rest_framework.authtoken.models import Token

from api.models import SanitaryEstablishment, SanitaryInspection, SanitaryRequirement, UserProfile
from api.test_owner_requirement_state import CODE, KEY, NEUTRAL, PUBLIC, Fixture

OLD_KEYS = {
    'business_name': str, 'business_type': str, 'barangay': str, 'permit_number': (str, type(None)),
    'permit_status': str, 'permit_status_label': str, 'permit_expiry_date': (str, type(None)),
    'days_left': (int, type(None)), 'is_expired': bool, 'renewal_notice': (str, type(None)),
    'expired_notice': (str, type(None)), 'suspended_notice': (str, type(None)),
    'requirements': list, 'requirements_note': (str, type(None)),
}
INSPECTIONS = '/api/sanitation/inspections/'


@override_settings(USE_SEED_DATA=False, TRACKING_CODE_KEY=KEY)
class OwnerInspectionResultHTTPTests(Fixture, LiveServerTestCase):
    host = '127.0.0.1'
    requests = 0

    @classmethod
    def tearDownClass(cls):
        try:
            print('Portal inspection-result real loopback HTTP requests:', cls.requests)
        finally:
            super().tearDownClass()

    def setUp(self):
        super().setUp()
        user = User.objects.create_user('synthetic_portal_result_staff')
        UserProfile.objects.update_or_create(user=user, defaults={'role': 'sanitation'})
        self.token = Token.objects.create(user=user).key

    def request(self, path, body=None, method='POST', authenticated=False):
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
            type(self).requests += 1
            return response.status, json.loads(response.read()), response.headers

    def lookup(self):
        caches['throttle'].clear()
        before = self.snapshot()
        code, body, headers = self.request(PUBLIC, {'code': CODE})
        self.assertEqual(code, 200, body)
        self.assertEqual(headers.get('Cache-Control'), 'no-store')
        self.assertNotIn('PRIVATE', json.dumps(body))
        self.assertEqual(self.snapshot(), before)
        return body

    def record_inspection(self, ticks, draft=False, names=None):
        """Record through the staff API; the server computes the result."""
        current = (SanitaryInspection.objects.filter(establishment=self.record, is_draft=False)
                   .order_by('-inspection_date', '-id').first())
        body = {'establishment': self.record.pk, 'inspection_date': self.today.isoformat(),
                'is_draft': draft, 'base_inspection_id': current.pk if current else None,
                'checklist_items': [{'requirement_name': name, 'is_complied': tick}
                                    for name, tick in zip(names or ['Requirement A', 'Requirement B'], ticks)]}
        code, saved, _ = self.request(INSPECTIONS, body, authenticated=True)
        self.assertEqual(code, 201, saved)
        return saved

    def states(self, body):
        return [(item['name'], item['submitted']) for item in body['requirements']]

    def test_never_inspected_and_drafts_only_have_no_result(self):
        body = self.lookup()
        self.assertIsNone(body['inspection_result'])
        self.assertEqual(self.states(body), [('Requirement A', None), ('Requirement B', None)])
        self.assertEqual(body['requirements_note'], NEUTRAL)
        self.record_inspection((True, True), draft=True)
        body = self.lookup()
        self.assertIsNone(body['inspection_result'])
        self.assertEqual(self.states(body), [('Requirement A', None), ('Requirement B', None)])
        self.assertEqual(body['requirements_note'], NEUTRAL)

    def test_all_some_none_complied_give_the_server_result(self):
        for ticks, code, label in (((True, True), 'good_standing', 'Good Standing'),
                                   ((True, False), 'for_completion', 'For Completion'),
                                   ((False, False), 'violation', 'Non-Compliant')):
            with self.subTest(code=code):
                saved = self.record_inspection(ticks)
                self.assertEqual(saved['status_after_inspection'], code)
                body = self.lookup()
                self.assertEqual(body['inspection_result'], {
                    'code': code, 'label': label, 'inspection_date': self.today.isoformat()})
                self.assertEqual([item['submitted'] for item in body['requirements']], list(ticks))
                self.assertIsNone(body['requirements_note'])

    def test_a_newer_draft_never_replaces_the_finalized_result(self):
        self.record_inspection((False, False))
        self.record_inspection((True, True), draft=True)
        body = self.lookup()
        self.assertEqual(body['inspection_result']['code'], 'violation')
        self.assertEqual([item['submitted'] for item in body['requirements']], [False, False])

    def test_requirement_added_after_inspection_is_not_yet_inspected(self):
        self.record_inspection((True, False))
        self.requirement('Requirement C')
        body = self.lookup()
        self.assertEqual(self.states(body), [
            ('Requirement A', True), ('Requirement B', False), ('Requirement C', None)])
        self.assertEqual(body['inspection_result']['code'], 'for_completion')
        self.assertIsNone(body['requirements_note'])

    def test_requirement_renamed_after_inspection_is_not_yet_inspected(self):
        self.record_inspection((True, True))
        SanitaryRequirement.objects.filter(pk=self.b.pk).update(requirement_name='Requirement B (reworded)')
        body = self.lookup()
        self.assertEqual(self.states(body), [('Requirement A', True), ('Requirement B (reworded)', None)])
        self.assertEqual(body['inspection_result']['code'], 'good_standing')

    def test_catalogue_change_removed_item_and_zero_requirement_type(self):
        self.record_inspection((False, True))
        self.a.delete()
        body = self.lookup()
        self.assertEqual(self.states(body), [('Requirement B', True)])
        self.assertEqual(body['inspection_result']['code'], 'for_completion')
        SanitaryRequirement.objects.filter(business_type=self.kind).delete()
        body = self.lookup()
        self.assertEqual(body['requirements'], [])
        self.assertEqual(body['requirements_note'], 'No requirements set yet')
        self.assertEqual(body['inspection_result']['code'], 'for_completion')

    def test_result_is_separate_from_the_permit(self):
        self.record_inspection((True, True))
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
            permit_status='suspended', permit_expiry_date=self.today - timedelta(days=1))
        body = self.lookup()
        self.assertEqual(body['permit_status'], 'expired')
        self.assertEqual(body['inspection_result']['label'], 'Good Standing')
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
            permit_status='active', permit_expiry_date=self.today + timedelta(days=30))
        self.record_inspection((False, False))
        body = self.lookup()
        self.assertEqual((body['permit_status'], body['inspection_result']['label']), ('active', 'Non-Compliant'))

    def test_old_client_shape_is_unchanged_plus_one_key(self):
        self.record_inspection((True, False))
        for body in (self.lookup(), self.lookup_never_inspected()):
            self.assertEqual(set(body), set(OLD_KEYS) | {'inspection_result'})
            for key, kind in OLD_KEYS.items():
                self.assertIsInstance(body[key], kind, key)
            self.assertTrue(all(set(item) == {'name', 'submitted', 'note'} for item in body['requirements']))
            self.assertTrue(all(item['submitted'] in (True, False, None) for item in body['requirements']))
            result = body['inspection_result']
            self.assertTrue(result is None or set(result) == {'code', 'label', 'inspection_date'})

    def lookup_never_inspected(self):
        SanitaryInspection.objects.filter(establishment=self.record).delete()
        return self.lookup()
