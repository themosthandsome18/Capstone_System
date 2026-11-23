"""Owned B5 HTTP verification only; never mounted by production api.urls.

Run exclusively through backend.settings_inspection_write_safety_test. Synthetic
catalogue writes and request barriers are local harness instrumentation, not API
features or production settings. No real storage or credentials are used.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
import unittest
import urllib.error
import urllib.request
import uuid

from django.contrib.auth.models import User
from django.db import connection, transaction
from django.urls import include, path
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from api.models import (ActivityLog, Notification, SanitaryBusinessType, SanitaryEstablishment,
    SanitaryInspection, SanitaryInspectionChecklistItem, SanitaryRequirement, UserProfile)
from api.services.inspection_rules import current_inspection, today_in_manila

CONTEXT = None
HOLD = lambda stage: None
WEB = '/api/sanitation/inspections/'
MOBILE = '/api/mobile/sanitation/inspections/'


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def catalogue_writer(request):
    # Actual ORM DML, with no cooperation from application catalogue-lock code.
    # PostgreSQL's own ROW EXCLUSIVE must conflict with finalization's SHARE.
    with transaction.atomic():
        action = request.data['action']
        if action == 'add':
            SanitaryRequirement.objects.create(business_type_id=request.data['kind'],
                permit_size='sp', requirement_name='Requirement C')
        elif action == 'remove':
            SanitaryRequirement.objects.filter(pk=request.data['target']).delete()
        elif action == 'rename':
            SanitaryRequirement.objects.filter(pk=request.data['target']).update(requirement_name='Renamed B')
        else:
            raise ValueError('Unknown synthetic action')
        HOLD('written')
    return Response({'ok': True})


urlpatterns = [path('api/', include('api.urls')), path('owned-b5-catalogue/', catalogue_writer)]


class InspectionHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.user = User.objects.create_user('owned_b5_http_staff')
        UserProfile.objects.update_or_create(user=cls.user, defaults={'role': 'sanitation'})
        cls.token = Token.objects.create(user=cls.user).key

    def setUp(self):
        suffix = uuid.uuid4().hex[:10]
        self.kind = SanitaryBusinessType.objects.create(name='Synthetic HTTP ' + suffix)
        self.reqs = [SanitaryRequirement.objects.create(business_type=self.kind, permit_size='sp',
            requirement_name='Requirement ' + name) for name in ('A', 'B')]
        self.record = SanitaryEstablishment.objects.create(business_name='Synthetic HTTP ' + suffix,
            owner_name='Synthetic', business_type=self.kind, permit_size='sp', barangay='Daungan',
            address='Synthetic', permit_status='suspended', compliance_status='good_standing')
        self.audit = Path(CONTEXT['descriptor']['root']) / 'b5-audit'
        self.permit_before = self.permits()

    def tearDown(self):
        self.assertEqual(self.permits(), self.permit_before, 'inspection altered permit/enforcement fields')

    def permits(self):
        return {key: value for key, value in SanitaryEstablishment.objects.values().get(pk=self.record.pk).items()
                if 'permit' in key or 'enforcement' in key}

    def body(self, **changes):
        return {'establishment': self.record.pk, 'inspection_date': '2026-03-10', 'is_draft': False,
            'checklist_items': [{'requirement_name': row.requirement_name, 'is_complied': True,
                                'notes': ' Exact synthetic note '} for row in self.reqs], **changes}

    def request(self, method, route, body=None, worker=0, headers=None, multipart=False):
        endpoint = CONTEXT['endpoints'][worker]
        request_headers = {'Authorization': 'Token ' + self.token, **(headers or {})}
        if multipart:
            boundary = 'OwnedB5Boundary'
            parts = []
            for key, value in body.items():
                parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n')
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="synthetic.jpg"\r\nContent-Type: image/jpeg\r\n\r\nowned fake upload\r\n--{boundary}--\r\n')
            data = ''.join(parts).encode()
            request_headers['Content-Type'] = 'multipart/form-data; boundary=' + boundary
        else:
            data = None if body is None else json.dumps(body).encode()
            request_headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(f"http://127.0.0.1:{endpoint['port']}{route}",
            data=data, headers=request_headers, method=method)
        try:
            response = urllib.request.urlopen(request, timeout=25)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            status = response.status
            result = json.loads(response.read())
            self.assertEqual(int(response.headers['X-B5-Worker']), endpoint['pid'])
        CONTEXT['http_requests'] += 1
        CONTEXT['cases'].append({'test': self._testMethodName, 'worker_pid': endpoint['pid'],
                                 'method': method, 'status': status})
        return status, result

    def draft(self):
        code, result = self.request('POST', WEB, self.body(is_draft=True))
        self.assertEqual(code, 201, result)
        return result['id']

    def saved(self, draft=False, base=None):
        return SanitaryInspection.objects.create(establishment=self.record, inspector_name='Synthetic saved',
            inspection_date='2026-03-10', is_draft=draft, base_inspection=base)

    def snapshot(self):
        return {model.__name__: list(model.objects.order_by('pk').values()) for model in
                (SanitaryInspection, SanitaryInspectionChecklistItem, SanitaryEstablishment, ActivityLog, Notification)}

    def reject(self, method, route, body, status, code=None, **kwargs):
        before = self.snapshot()
        actual, result = self.request(method, route, body, **kwargs)
        self.assertEqual(actual, status, result)
        if code:
            self.assertEqual(result['code'], code)
        self.assertEqual(self.snapshot(), before, 'rejected request partially wrote')

    def entered(self, tag):
        path = self.audit / (tag + '-entered')
        deadline = time.monotonic() + 10
        while not path.exists():
            if time.monotonic() > deadline:
                self.fail('Owned barrier not entered')
            time.sleep(.01)
        return int(path.read_text())

    def blocked_by(self, pid):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute('SELECT pid FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))', [pid])
                rows = cursor.fetchall()
            if rows:
                CONTEXT['cases'].append({'test': self._testMethodName, 'blocker': pid,
                    'blocked': [row[0] for row in rows], 'database_lock_wait_verified': True})
                return
            time.sleep(.01)
        self.fail('No actual PostgreSQL lock wait observed')

    def release(self, tag):
        (self.audit / (tag + '-release')).write_text('release')

    def test_two_drafts_same_existing_base_have_one_winner(self):
        base = self.saved()
        drafts = [self.draft(), self.draft()]
        history = list(SanitaryInspection.objects.filter(pk=base.pk).values())
        self.race_drafts(drafts)
        self.assertEqual(list(SanitaryInspection.objects.filter(pk=base.pk).values()), history)

    def test_two_known_empty_drafts_have_one_winner(self):
        drafts = [self.draft(), self.draft()]
        self.assertTrue(all(SanitaryInspection.objects.get(pk=pk).base_inspection_known_empty for pk in drafts))
        self.race_drafts(drafts)

    def race_drafts(self, drafts):
        tag = uuid.uuid4().hex
        before_rows = list(SanitaryInspectionChecklistItem.objects.order_by('pk').values())
        before_count = SanitaryInspection.objects.filter(establishment=self.record, is_draft=False).count()
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(self.request, 'PATCH', WEB + str(drafts[0]) + '/', {'is_draft': False},
                                0, {'X-B5-Hold': 'validated', 'X-B5-Tag': tag})
            try:
                pid = self.entered(tag)
                second = pool.submit(self.request, 'PATCH', WEB + str(drafts[1]) + '/', {'is_draft': False}, 1)
                self.blocked_by(pid)
            finally:
                self.release(tag)
            self.assertEqual(first.result()[0], 200)
            code, body = second.result()
            self.assertEqual(code, 409, body)
            self.assertEqual(body['code'], 'inspection_state_changed')
        self.assertEqual(SanitaryInspection.objects.filter(establishment=self.record, is_draft=False).count(), before_count + 1)
        self.assertTrue(SanitaryInspection.objects.get(pk=drafts[1]).is_draft)
        self.assertEqual(list(SanitaryInspectionChecklistItem.objects.order_by('pk').values()), before_rows)

    def test_catalogue_writes_first_block_then_reject_finalization(self):
        pk = self.draft()
        before = self.snapshot()
        tag = uuid.uuid4().hex
        with ThreadPoolExecutor(2) as pool:
            writer = pool.submit(self.request, 'POST', '/owned-b5-catalogue/',
                {'action': 'add', 'kind': self.kind.pk}, 1, {'X-B5-Hold': 'written', 'X-B5-Tag': tag})
            try:
                pid = self.entered(tag)
                finalizer = pool.submit(self.request, 'PATCH', WEB + str(pk) + '/', {'is_draft': False}, 0)
                self.blocked_by(pid)
            finally:
                self.release(tag)
            self.assertEqual(writer.result()[0], 200)
            code, result = finalizer.result()
            self.assertEqual((code, result['code']), (409, 'requirements_changed'))
        self.assertEqual(self.snapshot(), before)

    def test_finalization_first_blocks_catalogue_add_remove_and_rename(self):
        for action in ('add', 'remove', 'rename'):
            with self.subTest(action=action):
                pk = self.draft()
                tag = uuid.uuid4().hex
                with ThreadPoolExecutor(2) as pool:
                    finalizer = pool.submit(self.request, 'PATCH', WEB + str(pk) + '/', {'is_draft': False},
                        0, {'X-B5-Hold': 'validated', 'X-B5-Tag': tag})
                    try:
                        pid = self.entered(tag)
                        writer = pool.submit(self.request, 'POST', '/owned-b5-catalogue/',
                            {'action': action, 'target': self.reqs[-1].pk, 'kind': self.kind.pk}, 1)
                        self.blocked_by(pid)
                    finally:
                        self.release(tag)
                    self.assertEqual(finalizer.result()[0], 200)
                    self.assertEqual(writer.result()[0], 200)
                # Independent fixture for the next mutation, not a history rewrite.
                if action != 'rename':
                    self.setUp()

    def test_catalogue_add_remove_rename_after_resume_are_409(self):
        for action in ('add', 'remove', 'rename'):
            with self.subTest(action=action):
                pk = self.draft()
                self.assertEqual(self.request('POST', '/owned-b5-catalogue/',
                    {'action': action, 'target': self.reqs[-1].pk, 'kind': self.kind.pk}, worker=1)[0], 200)
                self.assertEqual(self.request('PATCH', WEB + str(pk) + '/', {'remarks': 'Resume'})[0], 200)
                self.reject('PATCH', WEB + str(pk) + '/', {'is_draft': False}, 409, 'requirements_changed')
                if action != 'rename':
                    self.setUp()

    def test_dates_and_exact_timestamp_id_ordering(self):
        low = self.saved(draft=True)
        for row in self.reqs:
            low.checklist_items.create(requirement_name=row.requirement_name, is_complied=True)
        high = self.saved()
        stamp = datetime(2026, 3, 10, 4, tzinfo=timezone.utc)
        SanitaryInspection.objects.filter(pk=high.pk).update(finalized_at=stamp)
        SanitaryInspection.objects.filter(pk=low.pk).update(base_inspection=high)
        self.reject('PATCH', WEB + str(low.pk) + '/', {'is_draft': False}, 400, 'older_than_current',
                    headers={'X-B5-Tie': 'yes'})
        code, result = self.request('POST', WEB, self.body(base_inspection_id=high.pk),
                                    headers={'X-B5-Tie': 'yes'})
        self.assertEqual(code, 201, result)
        self.assertEqual(current_inspection(self.record).pk, result['id'])
        for route in (WEB, MOBILE):
            self.reject('POST', route, self.body(inspection_date=(today_in_manila() + timedelta(days=1)).isoformat()),
                        400, 'future_inspection_date')
            self.reject('POST', route, self.body(inspection_date='2026-03-01'), 400, 'older_than_current')

    def test_legacy_unknown_remains_unknown_and_history_is_immutable(self):
        legacy = self.saved(draft=True)
        legacy.checklist_items.create(requirement_name='Retired legacy', is_complied=True, notes=' Exact historic note ')
        for row in self.reqs:
            legacy.checklist_items.create(requirement_name=row.requirement_name, is_complied=False)
        self.saved()
        children = list(legacy.checklist_items.order_by('pk').values())
        code, result = self.request('PATCH', WEB + str(legacy.pk) + '/', {'is_draft': False})
        self.assertEqual(code, 200, result)
        legacy.refresh_from_db()
        self.assertIsNone(legacy.base_inspection_id)
        self.assertFalse(legacy.base_inspection_known_empty)
        self.assertIsNone(legacy.expected_requirement_catalogue)
        self.assertEqual(result['status_after_inspection'], 'violation')
        self.assertEqual(list(legacy.checklist_items.order_by('pk').values()), children)
        self.reject('PATCH', WEB + str(legacy.pk) + '/', {'remarks': 'forbidden'}, 409, 'inspection_finalized')
        self.reject('DELETE', WEB + str(legacy.pk) + '/', None, 409, 'inspection_finalized')

    def test_base_clearing_reassignment_and_protected_metadata(self):
        base = self.saved()
        pk = self.draft()
        route = WEB + str(pk) + '/'
        self.reject('PATCH', route, {'base_inspection_id': None}, 400)
        other = SanitaryEstablishment.objects.create(business_name='Synthetic other', owner_name='Synthetic',
            business_type=self.kind, permit_size='sp', barangay='Daungan', address='Synthetic')
        self.reject('PATCH', route, {'establishment': other.pk}, 400)
        code, result = self.request('PATCH', route, {'expected_requirement_catalogue': {'forged': True},
                                                    'base_inspection_known_empty': True})
        self.assertEqual(code, 200)
        self.assertEqual(result['base_inspection_id'], base.pk)
        self.assertFalse(result['base_inspection_known_empty'])
        self.assertEqual(result['expected_requirement_catalogue']['version'], 1)

    def test_empty_catalogue_captured_but_cannot_finalize(self):
        SanitaryRequirement.objects.filter(business_type=self.kind).delete()
        code, result = self.request('POST', WEB, self.body(is_draft=True, checklist_items=[]))
        self.assertEqual(code, 201)
        self.assertEqual(result['expected_requirement_catalogue']['requirements'], [])
        self.reject('PATCH', WEB + str(result['id']) + '/', {'is_draft': False}, 400, 'no_requirements_configured')

    def test_automatic_status_and_legacy_mobile_omitted_base(self):
        for ticks, expected in (((True, True), 'good_standing'), ((True, False), 'for_completion'),
                                ((False, False), 'violation')):
            body = self.body(status_after_inspection='upcoming')
            for row, tick in zip(body['checklist_items'], ticks):
                row['is_complied'] = tick
            code, result = self.request('POST', MOBILE, body, worker=1)
            self.assertEqual(code, 201, result)
            self.assertEqual(result['status_after_inspection'], expected)
            self.record.refresh_from_db()
            self.assertEqual(self.record.compliance_status, expected)

    def test_mobile_unlocked_upload_precheck_has_documented_orphan_window(self):
        base = self.saved()
        tag = uuid.uuid4().hex
        with ThreadPoolExecutor(2) as pool:
            mobile = pool.submit(self.request, 'POST', MOBILE,
                {'establishment': self.record.pk, 'inspection_date': '2026-03-10',
                 'base_inspection_id': base.pk}, 1, {'X-B5-Hold': 'uploaded', 'X-B5-Tag': tag}, True)
            try:
                self.entered(tag)
                code, _ = self.request('POST', WEB, self.body(base_inspection_id=base.pk))
                self.assertEqual(code, 201)
            finally:
                self.release(tag)
            before = self.snapshot()
            code, result = mobile.result()
            self.assertEqual((code, result['code']), (409, 'inspection_state_changed'))
            self.assertEqual(self.snapshot(), before)
        self.assertTrue((self.audit / 'synthetic-upload').exists(), 'must accurately expose remaining orphan window')
