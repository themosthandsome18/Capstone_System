"""Household remarks: web <-> staff app round trip, exactly, without silent overwrites.

Real loopback HTTP; synthetic data only. The staff app reads households from the staff
bootstrap and writes them through the mobile survey endpoint (new) or a differential
PATCH (existing). An optional ``expected_remarks`` precondition turns a remarks edit made
on stale data into 409 ``remarks_changed`` with no write. Old clients (APK 1.2.6+16)
never send it and keep the previous behaviour.
"""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.contrib.auth.models import User
from django.core.cache import caches
from django.db import connection, connections, transaction
from django.test import LiveServerTestCase, TransactionTestCase, override_settings
from rest_framework.authtoken.models import Token

from api.models import HouseholdSanitationRecord, UserProfile
from api.serializers import HouseholdRemarksChanged, HouseholdSanitationRecordSerializer

WEB_LIST = '/api/households/records/'
MOBILE_SURVEY = '/api/mobile/sanitation/household-surveys/'
STAFF_BOOTSTRAP = '/api/mobile/sanitation/staff-bootstrap/'
# Outer spaces, tabs, CRLF and blank lines must all survive.
MOBILE_REMARKS = '  Mobile note line 1\r\n\n\tline 2 with tab  '
WEB_REMARKS = ' Web note: dog at the gate\nAsk for Aling Rosa.  '
# Every key the installed APK 1.2.6+16 reads from a staff-bootstrap household.
OLD_APK_KEYS = {
    'id', 'household_code', 'household_head', 'barangay', 'address', 'house_number', 'sitio',
    'sitio_reference', 'sitio_source', 'male_count', 'female_count', 'toilet_type',
    'septic_tank_type', 'water_source', 'water_level', 'waste_disposal', 'status', 'latitude',
    'longitude', 'last_survey_date', 'location_source', 'location_accuracy_m',
    'location_captured_at', 'location_reported_mock',
}


@override_settings(USE_SEED_DATA=False)
class HouseholdRemarksSyncHTTPTests(LiveServerTestCase):
    host = '127.0.0.1'

    def setUp(self):
        caches['throttle'].clear()
        user = User.objects.create_user('synthetic_household_staff')
        UserProfile.objects.update_or_create(user=user, defaults={'role': 'sanitation'})
        self.token = Token.objects.create(user=user).key

    def request(self, path, body=None, method='POST'):
        request = Request(self.live_server_url + path, method=method,
                          headers={'Content-Type': 'application/json',
                                   'Authorization': 'Token ' + self.token},
                          data=None if body is None else json.dumps(body).encode())
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            try:
                return response.status, json.loads(raw) if raw else None
            except ValueError:
                self.fail(f'{method} {path} -> {response.status}, not JSON: {raw[:300]!r}')

    def survey(self, **extra):
        return {'household_head': 'Synthetic Head', 'barangay': 'Daungan', 'address': 'Synthetic St',
                'male_count': 1, 'female_count': 2, 'toilet_type': 'water_sealed',
                'septic_tank_type': 'vault_sealed', 'water_level': 'level_3',
                'water_source': 'Deep well', 'waste_disposal': 'collected',
                'latitude': 14.19, 'longitude': 121.73, **extra}

    def bootstrap_row(self, record_id):
        status, data = self.request(STAFF_BOOTSTRAP, method='GET')
        self.assertEqual(status, 200, data)
        rows = [row for row in data['householdRecords'] if row['id'] == record_id]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def web_row(self, record_id):
        status, data = self.request(f'{WEB_LIST}{record_id}/', method='GET')
        self.assertEqual(status, 200, data)
        return data

    # -- staff app -> web ----------------------------------------------------------------

    def test_mobile_create_with_remarks_reaches_the_web_exactly(self):
        status, created = self.request(MOBILE_SURVEY, self.survey(remarks=MOBILE_REMARKS))
        self.assertEqual(status, 201, created)
        self.assertEqual(self.web_row(created['id'])['remarks'], MOBILE_REMARKS)
        status, listing = self.request(WEB_LIST, method='GET')
        self.assertEqual([row['remarks'] for row in listing if row['id'] == created['id']], [MOBILE_REMARKS])
        self.assertEqual(self.bootstrap_row(created['id'])['remarks'], MOBILE_REMARKS)

    def test_mobile_edit_of_remarks_reaches_the_web_exactly(self):
        status, created = self.request(WEB_LIST, self.survey(remarks=WEB_REMARKS))
        self.assertEqual(status, 201, created)
        seen = self.bootstrap_row(created['id'])['remarks']
        status, edited = self.request(f"{WEB_LIST}{created['id']}/",
                                      {'remarks': MOBILE_REMARKS, 'expected_remarks': seen}, 'PATCH')
        self.assertEqual(status, 200, edited)
        self.assertNotIn('expected_remarks', edited)
        self.assertEqual(self.web_row(created['id'])['remarks'], MOBILE_REMARKS)

    # -- web -> staff app ----------------------------------------------------------------

    def test_web_create_and_edit_reach_the_staff_app_exactly(self):
        status, created = self.request(WEB_LIST, self.survey(remarks=WEB_REMARKS))
        self.assertEqual(status, 201, created)
        row = self.bootstrap_row(created['id'])
        self.assertEqual(row['remarks'], WEB_REMARKS)
        status, edited = self.request(f"{WEB_LIST}{created['id']}/",
                                      {'remarks': '', 'expected_remarks': WEB_REMARKS}, 'PATCH')
        self.assertEqual(status, 200, edited)
        self.assertEqual(self.bootstrap_row(created['id'])['remarks'], '')
        status, edited = self.request(f"{WEB_LIST}{created['id']}/",
                                      {'remarks': WEB_REMARKS, 'expected_remarks': ''}, 'PATCH')
        self.assertEqual(status, 200, edited)
        self.assertEqual(self.bootstrap_row(created['id'])['remarks'], WEB_REMARKS)

    def test_staff_bootstrap_household_keys_are_a_superset_for_the_old_apk(self):
        status, created = self.request(WEB_LIST, self.survey(remarks=WEB_REMARKS))
        self.assertEqual(status, 201, created)
        row = self.bootstrap_row(created['id'])
        self.assertLessEqual(OLD_APK_KEYS, set(row))
        self.assertEqual(set(row) - OLD_APK_KEYS, {'remarks'})

    # -- no silent overwrite -------------------------------------------------------------

    def test_stale_remarks_edit_is_refused_on_both_write_paths(self):
        status, created = self.request(WEB_LIST, self.survey(remarks=WEB_REMARKS))
        self.assertEqual(status, 201, created)
        record_id, code = created['id'], created['household_code']
        before = HouseholdSanitationRecord.objects.get(pk=record_id)
        stale = 'What the other side saw before the web edit'
        for path, method, body in (
            (f'{WEB_LIST}{record_id}/', 'PATCH', {'remarks': MOBILE_REMARKS, 'male_count': 7,
                                                  'expected_remarks': stale}),
            (MOBILE_SURVEY, 'POST', self.survey(household_code=code, remarks=MOBILE_REMARKS,
                                                 male_count=7, expected_remarks=stale)),
        ):
            with self.subTest(path=path):
                status, data = self.request(path, body, method)
                self.assertEqual(status, 409, data)
                self.assertEqual(data['code'], 'remarks_changed')
                self.assertEqual(data['remarks'], WEB_REMARKS)
                self.assertIn('detail', data)
                after = HouseholdSanitationRecord.objects.get(pk=record_id)
                self.assertEqual(after.remarks, WEB_REMARKS)
                self.assertEqual(after.male_count, before.male_count)
                self.assertEqual(after.updated_at, before.updated_at)

    def test_current_expected_remarks_on_the_mobile_upsert_writes(self):
        status, created = self.request(WEB_LIST, self.survey(remarks=WEB_REMARKS))
        self.assertEqual(status, 201, created)
        status, data = self.request(MOBILE_SURVEY, self.survey(
            household_code=created['household_code'], remarks=MOBILE_REMARKS,
            expected_remarks=WEB_REMARKS))
        self.assertEqual(status, 201, data)
        self.assertNotIn('expected_remarks', data)
        self.assertEqual(self.web_row(created['id'])['remarks'], MOBILE_REMARKS)

    def test_expected_remarks_must_be_text(self):
        status, created = self.request(WEB_LIST, self.survey(remarks=WEB_REMARKS))
        self.assertEqual(status, 201, created)
        for value in (None, 5, ['x']):
            with self.subTest(value=value):
                status, data = self.request(f"{WEB_LIST}{created['id']}/",
                                            {'remarks': 'x', 'expected_remarks': value}, 'PATCH')
                self.assertEqual(status, 400, data)
                self.assertEqual(HouseholdSanitationRecord.objects.get(pk=created['id']).remarks, WEB_REMARKS)

    def test_new_household_ignores_expected_remarks(self):
        status, created = self.request(MOBILE_SURVEY, self.survey(remarks=MOBILE_REMARKS,
                                                                  expected_remarks='anything'))
        self.assertEqual(status, 201, created)
        self.assertEqual(self.web_row(created['id'])['remarks'], MOBILE_REMARKS)

    # -- old APK 1.2.6+16 request shapes are unchanged -----------------------------------

    def test_old_apk_survey_without_remarks_keeps_web_remarks(self):
        status, created = self.request(WEB_LIST, self.survey(remarks=WEB_REMARKS))
        self.assertEqual(status, 201, created)
        status, data = self.request(MOBILE_SURVEY, self.survey(household_code=created['household_code'],
                                                                male_count=4))
        self.assertEqual(status, 201, data)
        record = HouseholdSanitationRecord.objects.get(pk=created['id'])
        self.assertEqual((record.remarks, record.male_count), (WEB_REMARKS, 4))

    def test_old_apk_patch_without_precondition_is_unchanged(self):
        status, created = self.request(WEB_LIST, self.survey(remarks=WEB_REMARKS))
        self.assertEqual(status, 201, created)
        status, data = self.request(f"{WEB_LIST}{created['id']}/", {'male_count': 3}, 'PATCH')
        self.assertEqual(status, 200, data)
        record = HouseholdSanitationRecord.objects.get(pk=created['id'])
        self.assertEqual((record.remarks, record.male_count), (WEB_REMARKS, 3))
        status, data = self.request(f"{WEB_LIST}{created['id']}/", {'remarks': 'Plain write'}, 'PATCH')
        self.assertEqual(status, 200, data)
        self.assertEqual(HouseholdSanitationRecord.objects.get(pk=created['id']).remarks, 'Plain write')


@skipUnless(connection.vendor == 'postgresql', 'needs real row locks (owned PostgreSQL runner)')
class HouseholdRemarksRacePostgresTests(TransactionTestCase):
    """The precondition is decided under the household's row lock on the committed state:
    a remarks edit that commits first wins; a stale edit waiting on the lock gets 409."""

    def setUp(self):
        self.record = HouseholdSanitationRecord.objects.create(
            household_code='HH-SYN-RACE', household_head='Synthetic Head', barangay='Daungan',
            remarks=WEB_REMARKS, male_count=1, female_count=1, latitude=14.19, longitude=121.73)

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

    def late_edit(self, body):
        stale = HouseholdSanitationRecord.objects.get(pk=self.record.pk)  # loaded before the other write

        def work():
            serializer = HouseholdSanitationRecordSerializer(stale, data=body, partial=True)
            serializer.is_valid(raise_exception=True)
            try:
                serializer.save()
                return 'saved'
            except HouseholdRemarksChanged as error:
                return error.detail['code']
        return work

    def race(self, first_write, body):
        work = self.late_edit(body)
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                current = HouseholdSanitationRecord.objects.select_for_update().get(pk=self.record.pk)
                first_write(current)
                future = pool.submit(self.in_thread, work)
                self.wait_for_waiters(1)  # the late edit is blocked on the household row
            return future.result(timeout=30)

    def test_remarks_edit_committed_first_wins(self):
        def web_edit(current):
            current.remarks = 'Committed first'
            current.save(update_fields=['remarks', 'updated_at'])

        result = self.race(web_edit, {'remarks': MOBILE_REMARKS, 'male_count': 9,
                                      'expected_remarks': WEB_REMARKS})
        self.assertEqual(result, 'remarks_changed')
        record = HouseholdSanitationRecord.objects.get(pk=self.record.pk)
        self.assertEqual((record.remarks, record.male_count), ('Committed first', 1))

    def test_an_unrelated_edit_first_does_not_block_a_current_remarks_edit(self):
        def count_edit(current):
            current.female_count = 5
            current.save(update_fields=['female_count', 'updated_at'])

        result = self.race(count_edit, {'remarks': MOBILE_REMARKS, 'expected_remarks': WEB_REMARKS})
        self.assertEqual(result, 'saved')
        record = HouseholdSanitationRecord.objects.get(pk=self.record.pk)
        self.assertEqual((record.remarks, record.female_count), (MOBILE_REMARKS, 5))
