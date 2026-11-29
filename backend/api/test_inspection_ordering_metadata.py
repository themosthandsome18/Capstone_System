"""Report prerequisite: private read-only, microsecond-precise finalization metadata.

Use backend.settings_inspection_write_safety_test --unit, never normal settings.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone as utc_timezone
import hashlib
import json
from pathlib import Path
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth.models import User
from django.core.cache import caches
from django.db.backends.utils import CursorWrapper
from django.test import LiveServerTestCase, TestCase, override_settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection, SanitaryRequirement, UserProfile
from api.serializers import SanitaryInspectionSerializer
from api.services.inspection_rules import current_inspection
from api.services.tracking_codes import hash_tracking_code, normalize_tracking_code, owner_status_payload
from api.test_owner_requirement_state import KEYS as PUBLIC_KEYS

STAMP = datetime(2026,3,10,2,0,0,123456,tzinfo=utc_timezone.utc)
WIRE = '2026-03-10T10:00:00.123456+08:00'
WEB = '/api/sanitation/inspections/'
PUBLIC = '/api/mobile/sanitation/establishment-status/'
CODE = 'MBN-7KQ4-XP2M'  # Synthetic lookup in disposable data only.
KEY = 'synthetic-ordering-metadata-hmac'
OLD_FIELDS = {'id','establishment','establishment_name','establishment_address','business_type_name',
    'permit_size','barangay','inspector_name','inspection_date','next_due_date','findings','remarks',
    'status_after_inspection','status_after_inspection_label','photo_documentation','is_draft',
    'checklist_items','created_at','updated_at','base_inspection_id','base_inspection_known_empty',
    'expected_requirement_catalogue'}


def snapshot():
    # Hash exact model contents so a failed assertion cannot print test tokens.
    return {m._meta.label:hashlib.sha256(json.dumps(list(m._base_manager.order_by('pk').values()),
        default=str,sort_keys=True).encode()).hexdigest() for m in apps.get_models()}


@contextmanager
def observe_writes():
    seen=[]
    execute, many=CursorWrapper.execute, CursorWrapper.executemany
    def watch(real):
        def observed(cursor,sql,*args,**kwargs):
            verb=str(sql).lstrip().split(None,1)[0].upper()
            if verb in {'INSERT','UPDATE','DELETE','REPLACE','CREATE','ALTER','DROP','TRUNCATE'}:seen.append(verb)
            return real(cursor,sql,*args,**kwargs)
        return observed
    with patch.object(CursorWrapper,'execute',watch(execute)),patch.object(CursorWrapper,'executemany',watch(many)):
        yield seen


class Fixture:
    def setUp(self):
        caches['throttle'].clear()
        self.day=timezone.localdate()
        self.kind=SanitaryBusinessType.objects.create(name='Synthetic ordering type')
        SanitaryRequirement.objects.create(business_type=self.kind,permit_size='sp',requirement_name='Recorded requirement')
        self.record=SanitaryEstablishment.objects.create(business_name='Synthetic ordering establishment',
            owner_name='Synthetic owner',address='Synthetic',barangay='Daungan',business_type=self.kind,
            permit_size='sp',permit_number='SYNTHETIC-METADATA',permit_expiry_date=self.day+timedelta(days=30),
            tracking_code_hash=hash_tracking_code(normalize_tracking_code(CODE),KEY))
        self.user=self.person('sanitation')
        self.token=Token.objects.create(user=self.user).key
        self.row=self.saved(STAMP)
        self.legacy=self.saved(None)
        self.draft=self.saved(None,True)
        self.client=APIClient();self.client.force_authenticate(self.user)

    def person(self,role):
        user=User.objects.create_user('synthetic_metadata_'+str(User.objects.count()),password=None)
        if role is not None:UserProfile.objects.update_or_create(user=user,defaults={'role':role})
        return user

    def saved(self,stamp,draft=False):
        row=SanitaryInspection.objects.create(establishment=self.record,inspection_date=self.day,
            inspector_name='Recorded inspector',is_draft=draft,finalized_at=stamp,
            findings='Recorded finding',remarks='Recorded remark')
        row.checklist_items.create(requirement_name='Recorded requirement',is_complied=True,notes='Historical note')
        # Controlled legacy creation time, before the server times used below.
        SanitaryInspection.objects.filter(pk=row.pk).update(created_at=STAMP-timedelta(days=1))
        return row

    def body(self,**changes):
        return {'establishment':self.record.pk,'inspection_date':self.day.isoformat(),
            'checklist_items':[{'requirement_name':'Recorded requirement','is_complied':True}],**changes}

    def detail(self,row):return f'{WEB}{row.pk}/'

    def assert_private_row(self,body):
        self.assertEqual(set(body),OLD_FIELDS|{'finalized_at'})
        self.assertEqual(body['finalized_at'],WIRE)
        self.assertEqual(parse_datetime(body['finalized_at']),STAMP)
        self.assertEqual(body['checklist_items'][0]['notes'],'Historical note')


@override_settings(USE_SEED_DATA=False,TIME_ZONE='Asia/Manila',TRACKING_CODE_KEY=KEY)
class OrderingMetadataTests(Fixture,TestCase):
    def test_authorized_list_and_detail_keep_all_fields_and_microseconds(self):
        before=snapshot()
        with observe_writes() as writes:
            listed=self.client.get(WEB);detail=self.client.get(self.detail(self.row))
        self.assertEqual(listed.status_code,200);self.assertEqual(detail.status_code,200)
        self.assert_private_row(detail.data)
        self.assert_private_row(next(x for x in listed.data if x['id']==self.row.pk))
        self.assertEqual(writes,[]);self.assertEqual(snapshot(),before)

    def test_null_legacy_and_draft_values_do_not_fabricate_timestamps(self):
        for row in (self.legacy,self.draft):
            with self.subTest(draft=row.is_draft):
                response=self.client.get(self.detail(row));self.assertEqual(response.status_code,200)
                self.assertIn('finalized_at',response.data);self.assertIsNone(response.data['finalized_at'])
                row.refresh_from_db();self.assertIsNone(row.finalized_at)

    def test_iso_format_is_explicit_timezone_aware_and_read_only(self):
        field=SanitaryInspectionSerializer().fields.get('finalized_at')
        self.assertIsNotNone(field);self.assertTrue(field.read_only)
        with timezone.override('UTC'):
            self.assertEqual(SanitaryInspectionSerializer(self.row).data['finalized_at'],'2026-03-10T02:00:00.123456Z')
        for supplied in (None,'2001-01-01T00:00:00.000001Z','not a timestamp'):
            serializer=SanitaryInspectionSerializer(self.row,data={'finalized_at':supplied},partial=True)
            self.assertTrue(serializer.is_valid(),serializer.errors)
            self.assertNotIn('finalized_at',serializer.validated_data)

    def test_microsecond_difference_and_legacy_fallback_match_server_selection(self):
        later=self.saved(STAMP+timedelta(microseconds=1))
        SanitaryInspection.objects.filter(pk=self.legacy.pk).update(created_at=STAMP-timedelta(days=1))
        data=self.client.get(WEB).data
        for row in data:self.assertIn('finalized_at',row)
        parsed={r['id']:parse_datetime(r['finalized_at'] or r['created_at']) for r in data if not r['is_draft']}
        self.assertEqual(parsed[later.pk]-parsed[self.row.pk],timedelta(microseconds=1))
        self.assertEqual(max(parsed,key=lambda pk:(parsed[pk],pk)),current_inspection(self.record).pk)

    def test_client_input_cannot_set_creation_or_draft_finalization_time(self):
        for url in (WEB,'/api/mobile/sanitation/inspections/'):
            # Freeze only the writer's server timestamp, not B5's current date.
            with self.subTest(url=url),patch('api.serializers.timezone',wraps=timezone) as clock:
                clock.now.return_value=STAMP
                response=self.client.post(url,self.body(finalized_at='2001-01-01T00:00:00Z'),format='json')
                self.assertEqual(response.status_code,201,response.data)
                self.assertEqual(response.data.get('finalized_at'),WIRE)
                self.assertEqual(SanitaryInspection.objects.get(pk=response.data['id']).finalized_at,STAMP)
        response=self.client.patch(self.detail(self.draft),{'finalized_at':'2001-01-01T00:00:00Z'},format='json')
        self.assertEqual(response.status_code,200);self.draft.refresh_from_db();self.assertIsNone(self.draft.finalized_at)
        with patch('api.serializers.timezone',wraps=timezone) as clock:
            clock.now.return_value=STAMP+timedelta(seconds=1)
            response=self.client.patch(self.detail(self.draft),{'is_draft':False,'finalized_at':'2001-01-01T00:00:00Z'},format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data.get('finalized_at'),'2026-03-10T10:00:01.123456+08:00')

    def test_finalized_immutability_is_unchanged(self):
        before=snapshot()
        for method in ('patch','put','delete'):
            response=getattr(self.client,method)(self.detail(self.row),{'finalized_at':None,'remarks':'Forbidden'},format='json')
            self.assertEqual(response.status_code,409,response.data)
        self.assertEqual(snapshot(),before)

    def test_anonymous_and_other_roles_cannot_read_metadata(self):
        for role in ('anonymous','tourism','tourist',None,'admin'):
            client=APIClient()
            if role!='anonymous':client.force_authenticate(self.person(role))
            before=snapshot()
            response=client.get(self.detail(self.row))
            self.assertEqual(response.status_code,200 if role=='admin' else 401 if role=='anonymous' else 403)
            if role!='admin':self.assertNotIn('finalized_at',response.data)
            self.assertEqual(snapshot(),before)

    def test_public_tracking_payload_is_exactly_unchanged(self):
        before=snapshot();expected=owner_status_payload(self.record,self.day)
        response=APIClient().post(PUBLIC,{'code':CODE},format='json')
        self.assertEqual(response.status_code,200);self.assertEqual(response.json(),expected)
        self.assertEqual(set(response.data),PUBLIC_KEYS)
        self.assertEqual(response['Cache-Control'],'no-store')
        self.assertNotIn('finalized_at',json.dumps(response.data))
        self.assertTrue(all(set(item)=={'name','submitted','note'} for item in response.data['requirements']))
        self.assertEqual(snapshot(),before)


@override_settings(USE_SEED_DATA=False,TIME_ZONE='Asia/Manila',TRACKING_CODE_KEY=KEY)
class OrderingMetadataHTTPTests(Fixture,LiveServerTestCase):
    host='127.0.0.1'
    requests=0
    statuses=[]

    def request(self,method,path,body=None,token=True):
        headers={'Content-Type':'application/json'}
        if token:headers['Authorization']='Token '+self.token
        request=Request(self.live_server_url+path,method=method,headers=headers,
            data=None if body is None else json.dumps(body).encode())
        try:response=build_opener(ProxyHandler({})).open(request,timeout=15)
        except HTTPError as error:response=error
        with response:
            payload=json.loads(response.read());code=response.status
            type(self).requests+=1;type(self).statuses.append(code)
            if path==PUBLIC:self.assertEqual(response.headers.get('Cache-Control'),'no-store')
        return code,payload

    def test_real_report_reads_precision_nulls_and_zero_writes(self):
        before=snapshot()
        with observe_writes() as writes:
            code,body=self.request('GET',WEB);self.assertEqual(code,200)
            self.assert_private_row(next(r for r in body if r['id']==self.row.pk))
            for row in (self.row,self.legacy,self.draft):
                code,body=self.request('GET',self.detail(row));self.assertEqual(code,200)
                if row==self.row:self.assert_private_row(body)
                else:self.assertIn('finalized_at',body);self.assertIsNone(body['finalized_at'])
        self.assertEqual(writes,[]);self.assertEqual(snapshot(),before)

    def test_real_input_cannot_set_time_or_mutate_finalized_history(self):
        supplied='2001-01-01T00:00:00.000001Z'
        for url in (WEB,'/api/mobile/sanitation/inspections/'):
            start=timezone.now()
            code,body=self.request('POST',url,self.body(finalized_at=supplied));self.assertEqual(code,201,body)
            self.assertIn('finalized_at',body);stamp=parse_datetime(body['finalized_at'])
            self.assertLessEqual(start,stamp);self.assertLessEqual(stamp,timezone.now())
            self.assertEqual(SanitaryInspection.objects.get(pk=body['id']).finalized_at,stamp)
        code,body=self.request('PATCH',self.detail(self.draft),{'finalized_at':supplied,'remarks':'Draft edit'})
        self.assertEqual(code,200);self.assertIn('finalized_at',body);self.assertIsNone(body['finalized_at'])
        code,body=self.request('PATCH',self.detail(self.draft),{'is_draft':False,'finalized_at':supplied})
        self.assertEqual(code,200,body);self.assertIn('finalized_at',body);self.assertNotEqual(body['finalized_at'],supplied)
        before=snapshot()
        for method in ('PATCH','PUT','DELETE'):
            code,body=self.request(method,self.detail(self.row),{'finalized_at':supplied})
            self.assertEqual(code,409,body)
        self.assertEqual(snapshot(),before)

    def test_real_public_contract_and_unauthorized_access(self):
        expected=owner_status_payload(self.record,self.day);before=snapshot()
        code,body=self.request('POST',PUBLIC,{'code':CODE},token=False)
        self.assertEqual(code,200);self.assertEqual(body,expected);self.assertEqual(set(body),PUBLIC_KEYS)
        self.assertNotIn('finalized_at',json.dumps(body));self.assertEqual(snapshot(),before)
        code,body=self.request('GET',WEB,token=False);self.assertEqual(code,401)
        other=self.person('tourism');self.token=Token.objects.create(user=other).key
        before=snapshot();code,body=self.request('GET',self.detail(self.row));self.assertEqual(code,403)
        self.assertNotIn('finalized_at',body);self.assertEqual(snapshot(),before)

    @classmethod
    def tearDownClass(cls):
        try:super().tearDownClass()
        finally:
            receipt=Path(tempfile.mkdtemp(prefix='capstone-ordering-metadata-http-'))/'receipt.json'
            receipt.write_text(json.dumps({'requests':cls.requests,'statuses':cls.statuses,
                'isolated_loopback':True,'production_access':False,'env_reads_blocked':True},indent=2))
            print('Ordering metadata HTTP evidence:',receipt)
