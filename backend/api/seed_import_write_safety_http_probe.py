"""B7.2 owned command/HTTP acceptance. Never mounted in production URLs."""
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
import json
from pathlib import Path
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler
import uuid

from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection
from django.urls import include, path
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.authtoken.models import Token

from api import seeders
from api.permissions import module_required
from api.models import (SanitaryEstablishment, SanitaryInspection, SanitaryInspectionChecklistItem,
    SanitaryComplaint, SanitaryRequirement, SanitaryPermitRenewal, UserProfile)
from api.test_seed_import_write_safety import snapshot

ROOT = None
CONTEXT = None


@api_view(['POST'])
@module_required('sanitation')
def import_probe(request):
    # A fixed launcher-owned generated input; never accept paths/configuration.
    from api.management.commands import import_sanitary_permits as importer
    try:
        if request.data.get('fail'):
            with patch.object(importer,'sync_renewal',side_effect=RuntimeError('Injected')):
                call_command('import_sanitary_permits',str(ROOT/'synthetic.xlsx'),stdout=StringIO())
        else:
            call_command('import_sanitary_permits',str(ROOT/'synthetic.xlsx'),stdout=StringIO())
    except RuntimeError:
        return Response({'code':'injected_rollback'},status=400)
    return Response({'imported':True})


urlpatterns = [path('owned/import/',import_probe),path('api/',include('api.urls'))]


class SeedImportHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.user = User.objects.create_superuser('synthetic_b72',password=None)
        UserProfile.objects.update_or_create(user=cls.user,defaults={'role':'sanitation'})
        cls.token = Token.objects.create(user=cls.user).key
        cls.audit = Path(CONTEXT['descriptor']['root'])/'b72-audit'

    def request(self, method, route, body=None, worker=0, headers=None, authorized=True):
        endpoint=CONTEXT['endpoints'][worker]
        h={'Content-Type':'application/json',**(headers or {})}
        if authorized:h['Authorization']='Token '+self.token
        data=None if body is None else json.dumps(body).encode()
        req=Request(f"http://127.0.0.1:{endpoint['port']}{route}",data=data,method=method,headers=h)
        try:response=build_opener(ProxyHandler({})).open(req,timeout=35)
        except HTTPError as error:response=error
        with response:
            self.assertEqual(int(response.headers['X-B72-Worker']),endpoint['pid'])
            code=response.status;payload=json.loads(response.read())
        CONTEXT['http_requests']+=1
        CONTEXT['cases'].append({'test':self._testMethodName,'worker_pid':endpoint['pid'],'status':code,'method':method})
        return code,payload

    def test_00_owned_fixtures_preserve_scenarios_history_and_rollback(self):
        from mock_scripts.disposable_guard import _fresh_scope
        from mock_scripts.sanitation_fixtures import hydrate
        from mock_scripts import add_mock_data, update_all_mock_data
        from api.seed_data import SANITARY_ESTABLISHMENTS, SANITARY_INSPECTIONS
        with _fresh_scope(CONTEXT['cluster']) as context:
            hydrate(context)
            self.assertEqual(SanitaryEstablishment.objects.count(),len(SANITARY_ESTABLISHMENTS))
            self.assertEqual(SanitaryInspection.objects.count(),len(SANITARY_INSPECTIONS))
            for row in SANITARY_ESTABLISHMENTS:
                self.assertEqual(SanitaryEstablishment.objects.get(business_name=row['business_name']).compliance_status,row['compliance_status'])
            self.assertFalse(SanitaryInspection.objects.exclude(finalized_at=None).exists())
            self.assertFalse(SanitaryInspection.objects.exclude(base_inspection_id=None).exists())
            self.assertFalse(SanitaryInspection.objects.exclude(base_inspection_known_empty=False).exists())
            self.assertFalse(SanitaryInspection.objects.exclude(expected_requirement_catalogue=None).exists())
            before=self.history();hydrate(context);self.assertEqual(self.history(),before)
            history=SanitaryInspection.objects.first()
            history.checklist_items.first().delete() # Deliberately missing evidence must stay missing.
            SanitaryInspection.objects.create(establishment=history.establishment,inspection_date=history.inspection_date,
                                             inspector_name='Synthetic same-date')
            before=self.history();hydrate(context);self.assertEqual(self.history(),before)
            before=snapshot()
            with patch.object(SanitaryComplaint.objects,'create',side_effect=RuntimeError('Injected')), \
                 patch('random.random',return_value=1):
                with self.assertRaisesRegex(RuntimeError,'Injected'):add_mock_data.run(context)
            self.assertEqual(snapshot(),before)
            with patch.object(SanitaryInspection.objects,'bulk_create',side_effect=RuntimeError('Injected')):
                with self.assertRaisesRegex(RuntimeError,'Injected'):update_all_mock_data.run(context)
            self.assertEqual(snapshot(),before)
            # Retention is deliberately not disabled, even in owned tooling.
            from api.services.establishment_retention import EstablishmentDeletionProtected
            kind=SanitaryEstablishment.objects.first().business_type
            SanitaryEstablishment.objects.create(business_name='Test Establishment retained',
                owner_name='Synthetic',address='Synthetic',barangay='Daungan',business_type=kind)
            before=snapshot()
            with self.assertRaises(EstablishmentDeletionProtected):update_all_mock_data.run(context)
            self.assertEqual(snapshot(),before)
        # Capability expires even though we retained the Python object.
        with self.assertRaises(RuntimeError):hydrate(context)

    def history(self):
        return (list(SanitaryInspection.objects.order_by('pk').values()),
                list(SanitaryInspectionChecklistItem.objects.order_by('pk').values()))

    def prepare(self):
        self.record=SanitaryEstablishment.objects.get(business_name='AquaPure Refilling')
        # Force a legitimate incomplete-seed path. No inspection or permit data is deleted.
        SanitaryComplaint.objects.all().delete()
        seeders._SANITATION_DATA_READY=False
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(permit_number='SYN-1001-2025')
        # The input format uses WRS; matching classification prevents an unrelated
        # type change invalidating the checklist in these concurrency cases.
        from openpyxl import Workbook
        book=Workbook();sheet=book.active;sheet.title='WRS'
        sheet.append(['SYN-1001-2025','','','Synthetic owner','','Daungan',timezone.localdate(),'AquaPure Refilling'])
        book.save(Path(CONTEXT['descriptor']['root'])/'synthetic.xlsx');book.close()
        return self.record

    def finalize(self,worker=1,headers=None):
        names=list(SanitaryRequirement.objects.filter(business_type_id=self.record.business_type_id,
            permit_size=self.record.permit_size).order_by('pk').values_list('requirement_name',flat=True))
        self.assertTrue(names)
        code,result=self.request('POST','/api/sanitation/inspections/',{
            'establishment':self.record.pk,'inspection_date':timezone.localdate().isoformat(),
            'checklist_items':[{'requirement_name':name,'is_complied':False,'notes':'Synthetic evidence'} for name in names]
        },worker=worker,headers=headers)
        self.assertEqual(code,201,result);self.assertEqual(result['status_after_inspection'],'violation')
        return result

    def operate(self,operation,headers=None):
        if operation=='seeder':return self.request('GET','/api/sanitation/bootstrap/',headers=headers)
        return self.request('POST','/owned/import/',{},headers=headers)

    def entered(self,tag):
        target=self.audit/(tag+'-entered');deadline=time.monotonic()+15
        while not target.exists():
            if time.monotonic()>deadline:self.fail('Owned barrier not entered')
            time.sleep(.01)
        return int(target.read_text())

    def release(self,tag):(self.audit/(tag+'-release')).write_text('release')

    def wait_for_lock(self,pid):
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            with connection.cursor() as cursor:
                cursor.execute('SELECT pid FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))',[pid])
                waiting=[row[0] for row in cursor.fetchall()]
            if waiting:
                CONTEXT['cases'].append({'test':self._testMethodName,'blocker':pid,'blocked':waiting,'lock_wait_verified':True})
                return
            time.sleep(.01)
        self.fail('No actual PostgreSQL lock wait observed')

    def race(self,operation,inspection_first):
        self.prepare();before=self.history()
        tag=uuid.uuid4().hex
        hold={'X-B72-Hold':'inspection-validated' if inspection_first else operation+'-locked','X-B72-Tag':tag}
        with ThreadPoolExecutor(2) as pool:
            first=pool.submit(self.finalize,1,hold) if inspection_first else pool.submit(self.operate,operation,hold)
            try:
                pid=self.entered(tag)
                second=pool.submit(self.operate,operation) if inspection_first else pool.submit(self.finalize)
                self.wait_for_lock(pid)
            finally:self.release(tag)
            a=first.result();b=second.result()
        self.assertEqual((b if inspection_first else a)[0],200)
        self.record.refresh_from_db();self.assertEqual(self.record.compliance_status,'violation')
        after=self.history()
        self.assertEqual(after[0][:-1],before[0]);self.assertEqual(after[1][:len(before[1])],before[1])
        self.assertEqual(len(after[0]),len(before[0])+1)
        self.assert_permit_result(operation)

    def assert_permit_result(self,operation):
        from datetime import date
        self.record.refresh_from_db()
        if operation=='importer':
            self.assertEqual(self.record.permit_expiry_date,date(2025,12,31))
            self.assertEqual(self.record.permit_issued_date,timezone.localdate())
            self.assertEqual(self.record.permit_status,'renewal_due')
            self.assertTrue(self.record.has_permit)
            self.assertEqual(SanitaryPermitRenewal.objects.filter(establishment=self.record,
                permit_number='SYN-1001-2025').count(),1)
        else:
            from api.seed_data import SANITARY_ESTABLISHMENTS
            expected=next(row for row in SANITARY_ESTABLISHMENTS if row['business_name']==self.record.business_name)
            for field in ('has_permit','permit_number','permit_status','permit_issued_date','permit_expiry_date'):
                value=expected.get(field)
                if value and field.endswith('_date'):value=date.fromisoformat(value)
                self.assertEqual(getattr(self.record,field),value,field)

    def test_importer_first_then_waiting_inspection(self):self.race('importer',False)
    def test_inspection_first_then_waiting_importer(self):self.race('importer',True)
    def test_seeder_first_then_waiting_inspection(self):self.race('seeder',False)
    def test_inspection_first_then_waiting_seeder(self):self.race('seeder',True)

    def test_reimport_committed_finalization_and_command_rollback(self):
        self.prepare();self.finalize();before=self.history()
        self.assertEqual(self.operate('importer')[0],200)
        self.assertEqual(self.operate('importer')[0],200)
        self.record.refresh_from_db();self.assertEqual(self.record.compliance_status,'violation')
        self.assertEqual(self.history(),before)
        before=snapshot()
        self.assertEqual(self.request('POST','/owned/import/',{'fail':True})[0],400)
        self.assertEqual(snapshot(),before)

    def test_request_seeder_repeat_does_not_manufacture_or_change_history(self):
        self.prepare();before=self.history()
        self.assertEqual(self.operate('seeder')[0],200);self.assertEqual(self.operate('seeder')[0],200)
        self.assertEqual(self.history(),before)

    def test_unauthorized_command_probe_has_zero_writes(self):
        before=snapshot()
        self.assertEqual(self.request('POST','/owned/import/',{},authorized=False)[0],401)
        self.assertEqual(snapshot(),before)
