"""Sitio is no longer asked in any form (groupmate finding #5), so it must never be required.

Owner rules: (1) a Barangay change that sends no Sitio CLEARS the stored Sitio (text and list
link), because it belongs to the old Barangay; (2) an older client (APK 1.2.6+16) that sends a
Sitio with the Barangay change is validated as before (only a Sitio valid for the new Barangay);
(3) editing other fields without changing the Barangay keeps the stored Sitio untouched.
Real loopback HTTP; synthetic data.
"""
import json
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import LiveServerTestCase, override_settings
from rest_framework.authtoken.models import Token

from api.models import (
    Barangay, HouseholdSanitationRecord, SanitaryBusinessType, SanitaryEstablishment, Sitio,
    UserProfile,
)

HOUSEHOLDS = '/api/households/records/'
ESTABLISHMENTS = '/api/sanitation/establishments/'
MOBILE_SURVEY = '/api/mobile/sanitation/household-surveys/'
SITIO_KEYS = ('sitio', 'sitio_reference', 'sitio_source')


@override_settings(USE_SEED_DATA=False)
class SitioOptionalHTTPTests(LiveServerTestCase):
    host = '127.0.0.1'

    def setUp(self):
        caches['throttle'].clear()
        user = User.objects.create_user('synthetic_sitio_staff')
        UserProfile.objects.update_or_create(user=user, defaults={'role': 'sanitation'})
        self.token = Token.objects.create(user=user).key
        self.barangay = Barangay.objects.create(name='Synthetic Barangay A')
        self.other = Barangay.objects.create(name='Synthetic Barangay B')
        self.sitio = Sitio.objects.create(barangay=self.barangay, name='SYNTHETIC Sitio A')
        kind = SanitaryBusinessType.objects.create(name='Synthetic sitio type')
        self.cases = [
            (HOUSEHOLDS, HouseholdSanitationRecord,
             {'household_head': 'Synthetic household', 'toilet_type': 'water_sealed',
              'septic_tank_type': 'vault_sealed', 'water_level': 'level_3',
              'water_source': 'Deep well', 'waste_disposal': 'collected'}),
            (ESTABLISHMENTS, SanitaryEstablishment,
             {'business_name': 'Synthetic establishment', 'owner_name': 'Synthetic owner',
              'business_type': kind.pk, 'address': 'Synthetic address'}),
        ]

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

    def create(self, path, payload, **extra):
        status, data = self.request(path, {**payload, 'barangay': self.barangay.name,
                                           'latitude': 14.19, 'longitude': 121.73, **extra})
        self.assertEqual(status, 201, data)
        return data

    def stored(self, model, pk):
        return model.objects.filter(pk=pk).values_list(*SITIO_KEYS[:1], 'sitio_reference_id', 'sitio_source').get()

    def test_records_without_any_sitio_key_are_accepted(self):
        for path, model, payload in self.cases:
            with self.subTest(path=path):
                data = self.create(path, payload)
                self.assertEqual(self.stored(model, data['id']), ('', None, 'unknown'))
        status, data = self.request(MOBILE_SURVEY, {**self.cases[0][2], 'barangay': self.barangay.name,
                                                    'male_count': 1, 'latitude': 14.19, 'longitude': 121.73})
        self.assertEqual(status, 201, data)
        self.assertEqual(self.stored(HouseholdSanitationRecord, data['id']), ('', None, 'unknown'))

    def test_edits_without_sitio_keep_the_stored_sitio(self):
        for path, model, payload in self.cases:
            for extra, expected in (({'sitio_reference': self.sitio.pk},
                                     ('SYNTHETIC Sitio A', self.sitio.pk, 'configured')),
                                    ({'sitio': 'Legacy manual Sitio'},
                                     ('Legacy manual Sitio', None, 'manual'))):
                with self.subTest(path=path, stored=expected[0]):
                    data = self.create(path, payload, **extra)
                    self.assertEqual(self.stored(model, data['id']), expected)
                    status, saved = self.request(f"{path}{data['id']}/", {'address': 'Changed address'}, 'PATCH')
                    self.assertEqual(status, 200, saved)
                    self.assertEqual(self.stored(model, data['id']), expected)
                    self.assertEqual((saved['sitio'], saved['sitio_reference'], saved['sitio_source']), expected)

    def test_mobile_survey_without_sitio_keeps_the_stored_sitio(self):
        data = self.create(HOUSEHOLDS, self.cases[0][2], sitio_reference=self.sitio.pk)
        status, saved = self.request(MOBILE_SURVEY, {
            **self.cases[0][2], 'household_code': data['household_code'], 'barangay': self.barangay.name,
            'male_count': 3, 'latitude': 14.19, 'longitude': 121.73})
        self.assertEqual(status, 201, saved)
        self.assertEqual(self.stored(HouseholdSanitationRecord, data['id']),
                         ('SYNTHETIC Sitio A', self.sitio.pk, 'configured'))


    # -- rule 1: a Barangay change without a Sitio clears the stored Sitio ---------------

    def test_barangay_change_without_sitio_clears_the_stored_sitio(self):
        for path, model, payload in self.cases:
            for extra in ({'sitio_reference': self.sitio.pk}, {'sitio': 'Manual text'}, {}):
                with self.subTest(path=path, extra=extra):
                    data = self.create(path, payload, **extra)
                    status, saved = self.request(f"{path}{data['id']}/", {'barangay': self.other.name}, 'PATCH')
                    self.assertEqual(status, 200, saved)
                    self.assertEqual(saved['barangay'], self.other.name)
                    self.assertEqual((saved['sitio'], saved['sitio_reference'], saved['sitio_source']),
                                     ('', None, 'unknown'))
                    self.assertEqual(self.stored(model, data['id']), ('', None, 'unknown'))
        # The list entry itself is untouched; only the record's link is cleared.
        self.assertTrue(Sitio.objects.filter(pk=self.sitio.pk, is_active=True).exists())

    def test_mobile_survey_barangay_change_without_sitio_clears_the_stored_sitio(self):
        data = self.create(HOUSEHOLDS, self.cases[0][2], sitio_reference=self.sitio.pk)
        status, saved = self.request(MOBILE_SURVEY, {
            **self.cases[0][2], 'household_code': data['household_code'], 'barangay': self.other.name,
            'male_count': 3, 'latitude': 14.19, 'longitude': 121.73})
        self.assertEqual(status, 201, saved)
        self.assertEqual(self.stored(HouseholdSanitationRecord, data['id']), ('', None, 'unknown'))

    # -- rule 2: an older client that sends a Sitio is validated as before ----------------

    def test_old_client_sitio_with_a_barangay_change_is_validated_as_before(self):
        other_sitio = Sitio.objects.create(barangay=self.other, name='SYNTHETIC Sitio B')
        for path, model, payload in self.cases:
            with self.subTest(path=path, case='valid for the new Barangay'):
                data = self.create(path, payload, sitio_reference=self.sitio.pk)
                status, saved = self.request(f"{path}{data['id']}/", {
                    'barangay': self.other.name, 'sitio_reference': other_sitio.pk}, 'PATCH')
                self.assertEqual(status, 200, saved)
                self.assertEqual(self.stored(model, data['id']), ('SYNTHETIC Sitio B', other_sitio.pk, 'configured'))
            with self.subTest(path=path, case='Sitio of the old Barangay'):
                data = self.create(path, payload, sitio_reference=self.sitio.pk)
                before = (model.objects.filter(pk=data['id']).values('barangay').get()['barangay'],
                          self.stored(model, data['id']))
                status, body = self.request(f"{path}{data['id']}/", {
                    'barangay': self.other.name, 'sitio_reference': self.sitio.pk}, 'PATCH')
                self.assertEqual(status, 400, body)
                self.assertIn('sitio_reference', body)
                self.assertEqual((model.objects.filter(pk=data['id']).values('barangay').get()['barangay'],
                                  self.stored(model, data['id'])), before)
            with self.subTest(path=path, case='explicit clear (what APK 1.2.6+16 sends)'):
                data = self.create(path, payload, sitio_reference=self.sitio.pk)
                status, saved = self.request(f"{path}{data['id']}/", {
                    'barangay': self.other.name, 'sitio_reference': None, 'sitio': ''}, 'PATCH')
                self.assertEqual(status, 200, saved)
                self.assertEqual(self.stored(model, data['id']), ('', None, 'unknown'))
