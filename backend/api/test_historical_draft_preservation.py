"""Saved draft evidence is a snapshot, not a replaceable catalogue projection."""
from copy import deepcopy
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.contrib.auth.models import User
from django.test import LiveServerTestCase, TestCase, override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (
    SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection,
    SanitaryInspectionChecklistItem, SanitaryRequirement, UserProfile,
)


class HistoricalDraftFixture:
    def setUp(self):
        self.user = User.objects.create_user('synthetic_draft_editor')
        UserProfile.objects.create(user=self.user, role='sanitation')
        self.client = APIClient()
        self.token = Token.objects.create(user=self.user).key
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.token)
        self.kind = SanitaryBusinessType.objects.create(name='Synthetic changed catalogue')
        for name in ('Current A', 'Current B'):
            SanitaryRequirement.objects.create(business_type=self.kind, permit_size='sp',
                                              requirement_name=name)
        self.est = SanitaryEstablishment.objects.create(
            business_name='Synthetic draft establishment', owner_name='Synthetic Owner',
            business_type=self.kind, permit_size='sp', barangay='Abo-abo', address='Synthetic')
        self.draft = SanitaryInspection.objects.create(
            establishment=self.est, inspector_name='Stored original inspector', inspection_date='2026-11-20',
            is_draft=True, status_after_inspection='violation', findings='Stored findings', remarks='Stored remarks')
        for name, complied, notes in (
            (' Legacy retired item ', True, '  Original note\nsecond line  '),
            (' Legacy retired item ', False, 'Different duplicate note'),
            ('Current A', False, '  Current item note  '),
        ):
            self.draft.checklist_items.create(requirement_name=name, is_complied=complied, notes=notes)
        self.url = f'/api/sanitation/inspections/{self.draft.pk}/'

    def rows(self):
        return list(self.draft.checklist_items.order_by('id').values())

    def payload(self):
        return deepcopy(self.client.get(self.url).data['checklist_items'])


@override_settings(USE_SEED_DATA=False)
class HistoricalDraftPreservationTests(HistoricalDraftFixture, TestCase):
    def test_round_trip_keeps_exact_names_values_notes_and_ids(self):
        before = self.rows()
        for _ in range(2):
            response = self.client.patch(self.url, {'checklist_items': self.payload(),
                'status_after_inspection': 'violation', 'is_draft': True}, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(self.rows(), before)
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.inspector_name, 'Stored original inspector')
        self.assertEqual(self.draft.status_after_inspection, 'violation')

    def test_omitting_a_saved_item_is_rejected_without_writes(self):
        before = self.rows()
        response = self.client.patch(self.url, {'checklist_items': [
            item for item in self.payload() if item['requirement_name'] == 'Current A'
        ]}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.rows(), before)

    def test_omitted_existing_notes_are_preserved(self):
        before = self.rows()
        items = self.payload()
        for item in items:
            item.pop('notes')
        response = self.client.patch(self.url, {'checklist_items': items}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.rows(), before)

    def test_explicit_compliance_and_note_edits_keep_row_identity(self):
        items = self.payload()
        target = items[0]
        target['is_complied'] = not target['is_complied']
        target['notes'] = '  Explicit edited note\n  '
        response = self.client.patch(self.url, {'checklist_items': items}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        saved = self.draft.checklist_items.get(pk=target['id'])
        self.assertEqual(saved.requirement_name, target['requirement_name'])
        self.assertEqual(saved.is_complied, target['is_complied'])
        self.assertEqual(saved.notes, target['notes'])

    def test_omitted_compliance_values_are_not_reset(self):
        before = self.rows()
        items = self.payload()
        for item in items:
            item.pop('is_complied')
        response = self.client.patch(self.url, {'checklist_items': items}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.rows(), before)

    def test_current_catalogue_item_can_be_added_explicitly_once(self):
        original_ids = {row['id'] for row in self.rows()}
        items = self.payload() + [{'requirement_name': 'Current B', 'is_complied': False, 'notes': ''}]
        response = self.client.patch(self.url, {'checklist_items': items}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.patch(self.url, {'checklist_items': self.payload()}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.draft.checklist_items.count(), 4)
        self.assertTrue(original_ids <= set(self.draft.checklist_items.values_list('id', flat=True)))

    def test_finalization_retains_saved_historical_evidence(self):
        self.draft.checklist_items.filter(requirement_name='Current A').update(is_complied=True)
        before = self.rows()
        response = self.client.patch(self.url, {'is_draft': False,
            'status_after_inspection': 'for_completion', 'checklist_items': self.payload()}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.rows(), before)
        self.draft.refresh_from_db()
        self.assertFalse(self.draft.is_draft)
        self.assertEqual(self.draft.status_after_inspection, 'for_completion')

    def test_unknown_new_item_is_rejected_without_writes(self):
        before = self.rows()
        response = self.client.patch(self.url, {'checklist_items': self.payload() + [
            {'requirement_name': 'Invented requirement', 'is_complied': False}
        ]}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.rows(), before)

    def test_foreign_row_id_is_rejected(self):
        items = self.payload()
        items[0]['id'] = 999999
        response = self.client.patch(self.url, {'checklist_items': items}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.draft.checklist_items.count(), 3)

    def test_duplicate_row_id_is_rejected(self):
        items = self.payload()
        items[1]['id'] = items[0]['id']
        response = self.client.patch(self.url, {'checklist_items': items}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.draft.checklist_items.count(), 3)

    def test_historical_name_cannot_be_changed_by_id(self):
        before = self.rows()
        items = self.payload()
        items[0]['requirement_name'] = 'Current B'
        response = self.client.patch(self.url, {'checklist_items': items}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.rows(), before)

    def test_ambiguous_duplicate_names_without_ids_are_rejected(self):
        items = self.payload()
        for item in items:
            item.pop('id')
        response = self.client.patch(self.url, {'checklist_items': items}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_metadata_only_edit_preserves_saved_evidence(self):
        before = self.rows()
        response = self.client.patch(self.url, {'remarks': 'Explicit general note'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.rows(), before)

    def test_empty_saved_draft_stays_empty_without_catalogue_append(self):
        self.draft.checklist_items.all().delete()
        response = self.client.patch(self.url, {'checklist_items': [], 'is_draft': True}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.draft.checklist_items.count(), 0)
        response = self.client.patch(self.url, {'is_draft': False,
            'status_after_inspection': 'for_completion'}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_new_inspections_still_require_current_catalogue_names(self):
        payload = {'establishment': self.est.pk, 'inspection_date': '2026-11-20',
                   'status_after_inspection': 'for_completion', 'checklist_items': [
                       {'requirement_name': ' Legacy retired item ', 'is_complied': False}]}
        response = self.client.post('/api/sanitation/inspections/', payload, format='json')
        self.assertEqual(response.status_code, 400)
        payload['checklist_items'] = [{'requirement_name': 'Current A', 'is_complied': False}]
        response = self.client.post('/api/sanitation/inspections/', payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)


@override_settings(USE_SEED_DATA=False)
class HistoricalDraftHTTPTests(HistoricalDraftFixture, LiveServerTestCase):
    host = '127.0.0.1'

    def http(self, path, body=None, method='GET'):
        request = Request(self.live_server_url + path, method=method,
                          data=json.dumps(body).encode() if body is not None else None,
                          headers={'Content-Type': 'application/json', 'Authorization': 'Token ' + self.token})
        try:
            response = urlopen(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def payload(self):
        status, data = self.http(self.url)
        self.assertEqual(status, 200)
        return data['checklist_items']

    def test_real_http_save_reload_resave_preserves_exact_snapshot(self):
        before = self.rows()
        for method in ('PATCH', 'PUT'):
            status, data = self.http(self.url, {
                'establishment': self.est.pk, 'inspection_date': '2026-11-20',
                'is_draft': True, 'status_after_inspection': 'violation',
                'checklist_items': self.payload(),
            }, method)
            self.assertEqual(status, 200, data)
            self.assertEqual(self.rows(), before)
            self.assertEqual(data['status_after_inspection'], 'violation')
            self.assertEqual(data['inspector_name'], 'Stored original inspector')

    def test_real_http_omission_duplicate_and_unknown_are_non_destructive(self):
        original = self.payload()
        bad_id = deepcopy(original)
        bad_id[1]['id'] = bad_id[0]['id']
        unknown = original + [{'requirement_name': 'Invented requirement', 'is_complied': False}]
        for items in (original[1:], bad_id, unknown):
            before = self.rows()
            status, _ = self.http(self.url, {'checklist_items': items}, 'PATCH')
            self.assertEqual(status, 400)
            self.assertEqual(self.rows(), before)

    def test_real_http_stale_copy_cannot_drop_added_observation(self):
        stale = self.payload()
        status, _ = self.http(self.url, {'checklist_items': stale + [
            {'requirement_name': 'Current B', 'is_complied': False, 'notes': 'Explicit new observation'}
        ]}, 'PATCH')
        self.assertEqual(status, 200)
        before = self.rows()
        status, _ = self.http(self.url, {'checklist_items': stale}, 'PATCH')
        self.assertEqual(status, 400)
        self.assertEqual(self.rows(), before)

    def test_real_http_finalization_keeps_saved_historical_rows(self):
        self.draft.checklist_items.filter(requirement_name='Current A').update(is_complied=True)
        before = self.rows()
        status, data = self.http(self.url, {'is_draft': False,
            'status_after_inspection': 'for_completion', 'checklist_items': self.payload()}, 'PATCH')
        self.assertEqual(status, 200, data)
        self.assertEqual(self.rows(), before)
        self.assertEqual(data['status_after_inspection'], 'for_completion')

    def test_real_http_pool_catalogue_and_new_mobile_web_inspections(self):
        from importlib import import_module
        from types import SimpleNamespace
        from django.apps import apps
        from django.db import connection
        mapping = import_module('api.migrations.0080_pool_resort_requirements')
        mapping.add_pool_resort_requirements(apps, SimpleNamespace(connection=connection))
        kind = SanitaryBusinessType.objects.get(name='Pool / Resort')
        status, catalogue = self.http('/api/sanitation/business-types/')
        self.assertEqual(status, 200)
        pool = next(row for row in catalogue if row['id'] == kind.pk)
        for size, endpoint in (('sp', '/api/sanitation/inspections/'),
                               ('large', '/api/mobile/sanitation/inspections/')):
            names = [row['requirement_name'] for row in pool['requirements'] if row['permit_size'] == size]
            self.assertEqual(sorted(names), sorted(mapping.REQUIREMENTS))
            est = SanitaryEstablishment.objects.create(business_name='Synthetic pool ' + size,
                owner_name='Synthetic Owner', business_type=kind, permit_size=size,
                barangay='Abo-abo', address='Synthetic')
            status, data = self.http(endpoint, {'establishment': est.pk, 'inspection_date': '2026-11-20',
                'status_after_inspection': 'for_completion', 'findings': 'Synthetic conditions',
                'checklist_items': [{'requirement_name': name, 'is_complied': False,
                                     'notes': 'Synthetic observation'} for name in names]}, 'POST')
            self.assertEqual(status, 201, data)
            self.assertEqual(len(data['checklist_items']), 11)
            self.assertEqual(len({row['id'] for row in data['checklist_items']}), 11)
            self.assertTrue(all(row['notes'] == 'Synthetic observation' for row in data['checklist_items']))
