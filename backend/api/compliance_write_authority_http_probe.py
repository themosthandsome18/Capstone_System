"""B7.1 owned PostgreSQL HTTP tests; never mounted by production URLconf.

Admin uses actual session authentication, CSRF middleware and form submissions.
Request barriers are installed only by the owned test worker, not production.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from html.parser import HTMLParser
from http.cookies import SimpleCookie
import json
from pathlib import Path
import time
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler
import uuid

from django.apps import apps
from django.contrib import admin
from django.contrib.auth.models import User
from django.contrib.sessions.backends.db import SessionStore
from django.db import connection
from django.urls import include,path
from django.utils import timezone
from rest_framework.authtoken.models import Token
from api.models import SanitaryBusinessType,SanitaryEstablishment,SanitaryPermitRenewal,SanitaryRequirement,UserProfile

CONTEXT=None
urlpatterns=[path('admin/',admin.site.urls),path('api/',include('api.urls'))]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


class FormFields(HTMLParser):
    def __init__(self,html):
        super().__init__();self.fields={};self.select=None;self.textarea=None;self.feed(html)
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs);name=attrs.get('name')
        if tag=='input' and name and attrs.get('type')!='file':
            if attrs.get('type') not in ('checkbox','radio') or 'checked' in attrs:
                self.fields[name]=attrs.get('value','on' if attrs.get('type')=='checkbox' else '')
        if tag=='select':self.select=name
        if tag=='option' and self.select and 'selected' in attrs:self.fields[self.select]=attrs.get('value','')
        if tag=='textarea' and name:self.textarea=name;self.fields[name]=''
    def handle_data(self,data):
        if self.textarea:self.fields[self.textarea]+=data
    def handle_endtag(self,tag):
        if tag=='select':self.select=None
        if tag=='textarea':self.textarea=None


class ComplianceHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.user=User.objects.create_superuser('synthetic_b71_admin',password=None)
        UserProfile.objects.update_or_create(user=cls.user,defaults={'role':'admin'})
        cls.token=Token.objects.create(user=cls.user).key
        session=SessionStore()
        session['_auth_user_id']=str(cls.user.pk)
        session['_auth_user_backend']='django.contrib.auth.backends.ModelBackend'
        session['_auth_user_hash']=cls.user.get_session_auth_hash();session.save()
        cls.session_key=session.session_key

    def setUp(self):
        suffix=uuid.uuid4().hex[:10]
        self.kind=SanitaryBusinessType.objects.create(name='Synthetic B71 '+suffix)
        for name in ('A','B'):SanitaryRequirement.objects.create(business_type=self.kind,permit_size='sp',requirement_name=name)
        self.record=SanitaryEstablishment.objects.create(business_name='Synthetic B71 '+suffix,owner_name='Synthetic',
            address='Synthetic',business_type=self.kind,barangay='Daungan',permit_size='sp',remarks='Original',
            compliance_status='for_completion',permit_status='renewal_due')
        self.renewal=SanitaryPermitRenewal.objects.create(renewal_id='SYNTHETIC-'+suffix,establishment=self.record,
            permit_number='SYNTHETIC-'+suffix,expiration_date=timezone.localdate()+timedelta(days=5),stage='approved')
        self.audit=Path(CONTEXT['descriptor']['root'])/'b71-audit'
        self.cookies={'sessionid':self.session_key}
        self.admin_path=f'/admin/api/sanitaryestablishment/{self.record.pk}/change/'
        self.api_path=f'/api/sanitation/establishments/{self.record.pk}/'

    def snapshot(self):
        return {m._meta.label:list(m._base_manager.order_by('pk').values()) for m in apps.get_models()}

    def request(self,method,route,body=None,worker=0,headers=None,admin_request=False,authenticated=True):
        endpoint=CONTEXT['endpoints'][worker];request_headers=dict(headers or {})
        if admin_request:
            request_headers['Cookie']='; '.join(k+'='+v for k,v in self.cookies.items())
            request_headers['Content-Type']='application/x-www-form-urlencoded'
            data=None if body is None else urlencode(body).encode()
        else:
            if authenticated:request_headers['Authorization']='Token '+self.token
            request_headers['Content-Type']='application/json'
            data=None if body is None else json.dumps(body).encode()
        request=Request(f"http://127.0.0.1:{endpoint['port']}{route}",data=data,method=method,headers=request_headers)
        try:response=build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=30)
        except HTTPError as error:response=error
        with response:
            self.assertEqual(int(response.headers['X-B71-Worker']),endpoint['pid'])
            if admin_request:
                for raw in response.headers.get_all('Set-Cookie',[]):
                    cookie=SimpleCookie();cookie.load(raw)
                    self.cookies.update({k:v.value for k,v in cookie.items()})
            raw=response.read();status=response.status
            body=raw.decode() if admin_request else json.loads(raw)
        CONTEXT['http_requests']+=1
        CONTEXT['cases'].append({'test':self._testMethodName,'worker_pid':endpoint['pid'],
                                'method':method,'admin':admin_request,'status':status})
        return status,body

    def form(self,worker=0):
        code,html=self.request('GET',self.admin_path,worker=worker,admin_request=True)
        self.assertEqual(code,200)
        fields=FormFields(html).fields
        self.assertIn('csrfmiddlewaretoken',fields)
        self.assertNotIn('compliance_status',fields,'Admin must not render an editable compliance field')
        fields['remarks']='Approved admin edit'
        fields['compliance_status']='good_standing' # Forged input must be harmless too.
        fields['_save']='Save'
        return fields

    def finalize(self,worker=1,headers=None):
        code,result=self.request('POST','/api/sanitation/inspections/',{
            'establishment':self.record.pk,'inspection_date':timezone.localdate().isoformat(),
            'checklist_items':[{'requirement_name':name,'is_complied':False,'notes':'Synthetic historical note'} for name in ('A','B')]
        },worker=worker,headers=headers)
        self.assertEqual(code,201,result)
        self.assertEqual(result['status_after_inspection'],'violation')
        return result

    def operate(self,operation,worker=0,headers=None,form=None):
        if operation=='admin':
            return self.request('POST',self.admin_path,form,worker,headers,True)
        return self.request('PATCH',f'/api/sanitation/renewals/{self.renewal.pk}/',
                            {'action':'mark_released' if operation=='release' else 'resolve_overdue'},worker,headers)

    def stored(self):return SanitaryEstablishment.objects.values().get(pk=self.record.pk)

    def assert_result(self,operation):
        row=self.stored();self.assertEqual(row['compliance_status'],'violation')
        if operation=='admin':
            self.assertEqual(row['remarks'],'Approved admin edit')
            self.assertEqual(row['permit_status'],'renewal_due')
        else:
            self.assertEqual(row['permit_status'],'active')
            self.assertEqual(row['remarks'],'Original')
            if operation=='release':
                self.assertTrue(row['has_permit'])
                self.assertEqual(row['permit_number'],self.renewal.permit_number)
            self.assertIsNotNone(row['permit_expiry_date'])

    def entered(self,tag):
        target=self.audit/(tag+'-entered');deadline=time.monotonic()+12
        while not target.exists():
            if time.monotonic()>deadline:self.fail('Owned barrier not entered')
            time.sleep(.01)
        return int(target.read_text())

    def release(self,tag):(self.audit/(tag+'-release')).write_text('release')

    def wait_for_lock(self,pid):
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            with connection.cursor() as cursor:
                cursor.execute('SELECT pid FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))',[pid])
                waiting=[row[0] for row in cursor.fetchall()]
            if waiting:
                CONTEXT['cases'].append({'test':self._testMethodName,'blocker':pid,'blocked':waiting,'lock_wait_verified':True})
                return
            time.sleep(.01)
        self.fail('No actual PostgreSQL lock wait observed')

    def earlier_loaded(self,operation):
        form=self.form() if operation=='admin' else None
        tag=uuid.uuid4().hex
        with ThreadPoolExecutor(2) as pool:
            earlier=pool.submit(self.operate,operation,0,{'X-B71-Hold': 'admin-loaded' if operation=='admin' else 'renewal-loaded',
                                                       'X-B71-Tag':tag},form)
            try:
                self.entered(tag)
                self.finalize(worker=1)
            finally:self.release(tag)
            self.assertEqual(earlier.result()[0],302 if operation=='admin' else 200)
        self.assert_result(operation)

    def inspection_first(self,operation):
        tag=uuid.uuid4().hex;form=self.form() if operation=='admin' else None
        with ThreadPoolExecutor(2) as pool:
            first=pool.submit(self.finalize,1,{'X-B71-Hold':'inspection-validated','X-B71-Tag':tag})
            try:
                pid=self.entered(tag)
                following=pool.submit(self.operate,operation,0,None,form)
                self.wait_for_lock(pid)
            finally:self.release(tag)
            first.result();self.assertEqual(following.result()[0],302 if operation=='admin' else 200)
        self.assert_result(operation)

    def test_admin_earlier_loaded_then_inspection_then_admin_commit(self):self.earlier_loaded('admin')
    def test_release_earlier_loaded_then_inspection_then_release_commit(self):self.earlier_loaded('release')
    def test_overdue_earlier_loaded_then_inspection_then_overdue_commit(self):self.earlier_loaded('overdue')
    def test_inspection_lock_then_waiting_admin(self):self.inspection_first('admin')
    def test_inspection_lock_then_waiting_release(self):self.inspection_first('release')
    def test_inspection_lock_then_waiting_overdue(self):self.inspection_first('overdue')

    def committed_first(self,operation):
        final=self.finalize(worker=1)
        from api.models import SanitaryInspection,SanitaryInspectionChecklistItem
        history=list(SanitaryInspection.objects.filter(pk=final['id']).values())
        items=list(SanitaryInspectionChecklistItem.objects.filter(inspection_id=final['id']).order_by('pk').values())
        form=self.form(worker=0) if operation=='admin' else None
        self.assertEqual(self.operate(operation,worker=0,form=form)[0],302 if operation=='admin' else 200)
        self.assert_result(operation)
        self.assertEqual(list(SanitaryInspection.objects.filter(pk=final['id']).values()),history)
        self.assertEqual(list(SanitaryInspectionChecklistItem.objects.filter(inspection_id=final['id']).order_by('pk').values()),items)

    def test_committed_inspection_then_admin(self):self.committed_first('admin')
    def test_committed_inspection_then_release(self):self.committed_first('release')
    def test_committed_inspection_then_overdue(self):self.committed_first('overdue')

    def test_authenticated_create_patch_put_cannot_assign_compliance(self):
        code,result=self.request('POST','/api/sanitation/establishments/',{
            'business_name':'Synthetic API new','owner_name':'Synthetic','address':'Synthetic','barangay':'Daungan',
            'business_type':self.kind.pk,'permit_size':'sp','compliance_status':'good_standing'})
        self.assertEqual(code,201,result);self.assertEqual(result['compliance_status'],'not_yet_inspected')
        self.finalize()
        for method in ('PATCH','PUT'):
            code,result=self.request(method,self.api_path,{'business_name':self.record.business_name,
                'owner_name':'Synthetic','address':'Synthetic','barangay':'Daungan','business_type':self.kind.pk,
                'permit_size':'sp','remarks':'Legitimate edit','compliance_status':'invented'})
            self.assertEqual(code,200,result);self.assertEqual(result['compliance_status'],'violation')
            self.assertEqual(result['remarks'],'Legitimate edit')

    def test_real_admin_unauthorized_invalid_and_csrf_requests_have_no_partial_writes(self):
        form=self.form()
        before=self.snapshot()
        self.assertEqual(self.request('PATCH',self.api_path,{'compliance_status':'good_standing'},authenticated=False)[0],401)
        self.assertEqual(self.request('PATCH',self.api_path,{'business_type':999999})[0],400)
        form.pop('csrfmiddlewaretoken')
        self.assertEqual(self.request('POST',self.admin_path,form,admin_request=True)[0],403)
        self.assertEqual(self.snapshot(),before)

    def test_renewal_cannot_lift_suspension_or_change_compliance(self):
        self.finalize()
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(enforcement_stage='suspension',permit_status='suspended')
        for operation in ('release','overdue'):
            self.assertEqual(self.operate(operation)[0],200)
            self.assertEqual(self.stored()['permit_status'],'suspended')
            self.assertEqual(self.stored()['compliance_status'],'violation')
        form=self.form();form['permit_status']='active'
        before=self.snapshot()
        self.assertEqual(self.request('POST',self.admin_path,form,admin_request=True)[0],200)
        self.assertEqual(self.snapshot(),before)

    def test_finalized_history_and_permit_survive_rejected_inspection(self):
        final=self.finalize();before=self.snapshot()
        self.assertEqual(self.request('PATCH',f"/api/sanitation/inspections/{final['id']}/",{'remarks':'forbidden'})[0],409)
        self.assertEqual(self.snapshot(),before)
